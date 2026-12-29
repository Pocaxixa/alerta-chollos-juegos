import json
import os
import re
import time
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup
from unidecode import unidecode

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
ARCHIVO_HISTORIAL = "ofertas_enviadas.json"
ARCHIVO_CACHE = "cache_titulos_bgg.json"
BGG_TOKEN = os.environ["BGG_TOKEN"]
URL_BGG_GEEKLIST = "https://boardgamegeek.com" + "/xmlapi/geeklist/387123"

URL_MISUT = "https://misutmeeple.com" + "/resenas-list/"
URL_BGG_GEEKLIST = "https://boardgamegeek.com" + "/xmlapi/geeklist/387123"
URL_TONE = "https://t0n3chollos.es" + "/categoria/juegos-de-mesa"
URL_TELEGRAM = "https://api." + f"telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

PALABRAS_IDIOMA_EXCLUIDAS = [
    "aleman", "ingles", "frances", "italiano", "portugues",
    "german", "english", "french", "italian", "edicion en", "version en",
    "importacion", "version importada"
]

def normalizar(texto):
    return unidecode(texto).lower().strip()

def obtener_sobresalientes_misut():
    resp = requests.get(URL_MISUT, headers=HEADERS, timeout=20)
    print("Estado Misut Meeple:", resp.status_code)
    soup = BeautifulSoup(resp.text, "html.parser")
    sobresalientes = set()

    for elem in soup.find_all(["tr", "li", "div", "article"]):
        html_str = normalizar(str(elem))
        if len(html_str) > 2500:
            continue
        if "sobresaliente" in html_str:
            enlace = elem.find("a", href=re.compile(r"misutmeeple\.com/\d{4}/"))
            if enlace:
                titulo = enlace.get_text(strip=True)
                titulo = re.sub(r"^reseña:\s*", "", titulo, flags=re.IGNORECASE).strip()
                titulo_norm = normalizar(titulo)
                if len(titulo_norm) > 2:
                    sobresalientes.add(titulo_norm)

    return sobresalientes

def obtener_top_solo_bgg():
    headers_bgg = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Authorization": f"Bearer {BGG_TOKEN}"
    }
    resp = requests.get(URL_BGG_GEEKLIST, headers=headers_bgg, timeout=25)
    print("Estado BGG Geeklist:", resp.status_code)
    top_solo = {}

    if resp.status_code != 200:
        return top_solo

    root = ET.fromstring(resp.content)
    items = root.findall("item")
    total_items = len(items)

    # La lista 387123 va ordenada en cuenta atrás (#300 -> #1)
    for indice, item in enumerate(items):
        nombre_juego = item.attrib.get("objectname", "")
        if not nombre_juego:
            continue

        match_num = re.match(r"^#?(\d+)[\.\-\)\:]\s*(.+)$", nombre_juego.strip())
        if match_num:
            puesto = int(match_num.group(1))
            nombre_limpio = match_num.group(2)
        else:
            puesto = total_items - indice
            nombre_limpio = nombre_juego

        titulo_norm = normalizar(nombre_limpio)
        if len(titulo_norm) > 2 and titulo_norm not in top_solo:
            top_solo[titulo_norm] = puesto

    return top_solo

def es_idioma_extranjero(texto_completo):
    texto_norm = normalizar(texto_completo)
    return any(palabra in texto_norm for palabra in PALABRAS_IDIOMA_EXCLUIDAS)

def obtener_titulo_original_tone(link_oferta, cache):
    if link_oferta in cache:
        return cache[link_oferta]

    try:
        time.sleep(0.6)  # Pausa breve para no saturar t0n3 Chollos
        resp = requests.get(link_oferta, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            cache[link_oferta] = ""
            return ""

        soup = BeautifulSoup(resp.text, "html.parser")
        texto_pagina = soup.get_text("\n", strip=True)

        # Buscamos el bloque "Título original" seguido del nombre en inglés
        match = re.search(r"T[íi]tulo original\s*\n+\s*([^\n]+)", texto_pagina, re.IGNORECASE)
        if match:
            titulo_orig = normalizar(match.group(1))
            cache[link_oferta] = titulo_orig
            return titulo_orig
    except Exception as e:
        print(f"Error leyendo ficha {link_oferta}: {e}")

    cache[link_oferta] = ""
    return ""

def coincide_titulo(juego_lista, titulo_oferta):
    if not titulo_oferta or len(titulo_oferta) < 3:
        return False
    return (
        juego_lista == titulo_oferta
        or titulo_oferta.startswith(juego_lista + " ")
        or titulo_oferta.startswith(juego_lista + ":")
    )

def revisar_ofertas(misut_set, bgg_dict, enviados, cache):
    resp = requests.get(URL_TONE, headers=HEADERS, timeout=20)
    print("Estado t0n3 Chollos:", resp.status_code)
    soup = BeautifulSoup(resp.text, "html.parser")
    nuevas_alertas = []

    enlaces = soup.find_all("a", href=re.compile(r"/(oferta|juego)/"))
    print("Enlaces de ofertas detectados en página:", len(enlaces))

    for enlace_tag in enlaces:
        link = enlace_tag["href"]
        if not link.startswith("http"):
            link = "https://t0n3chollos.es" + link

        if link in enviados:
            continue

        titulo_raw = enlace_tag.get_text(strip=True)
        if not titulo_raw or titulo_raw.lower() in ["ver ficha", "abrir oferta", "ir", "abrir ficha"]:
            continue

        contenedor = enlace_tag.find_parent(["article", "div", "li"])
        texto_contenedor = contenedor.get_text(" ", strip=True) if contenedor else titulo_raw

        # Descartamos estrictamente cualquier edición que no sea en español
        if es_idioma_extranjero(texto_contenedor):
            continue

        titulo_norm = normalizar(titulo_raw)
        titulo_limpio = re.sub(r"★.*$", "", titulo_norm).strip()

        # Obtenemos también el título original en inglés desde la ficha de t0n3 Chollos
        titulo_original = obtener_titulo_original_tone(link, cache)
        candidatos = {titulo_limpio}
        if titulo_original:
            candidatos.add(titulo_original)

        motivos = []

        # 1. Comprobamos Misut Meeple (contra título en español y original)
        for juego in misut_set:
            if any(coincide_titulo(juego, cand) for cand in candidatos):
                motivos.append("Sobresaliente Misut")
                break

        # 2. Comprobamos BGG Top Solo Games (contra título en español y original)
        for juego, puesto in bgg_dict.items():
            if any(coincide_titulo(juego, cand) for cand in candidatos):
                motivos.append(f"Top Solo Games (#{puesto})")
                break

        if motivos:
            motivo_texto = " + ".join(motivos)
            nuevas_alertas.append((titulo_raw, titulo_original, link, motivo_texto))
            enviados.add(link)

    return nuevas_alertas

def enviar_telegram(mensaje):
    resp = requests.post(URL_TELEGRAM, data={"chat_id": TELEGRAM_CHAT_ID, "text": mensaje})
    print("Respuesta Telegram:", resp.status_code, resp.text)

def main():
    if os.path.exists(ARCHIVO_HISTORIAL):
        with open(ARCHIVO_HISTORIAL, "r", encoding="utf-8") as f:
            enviados = set(json.load(f))
    else:
        enviados = set()

    if os.path.exists(ARCHIVO_CACHE):
        with open(ARCHIVO_CACHE, "r", encoding="utf-8") as f:
            cache = json.load(f)
    else:
        cache = {}

    misut_set = obtener_sobresalientes_misut()
    print(f"Juegos sobresalientes Misut cargados: {len(misut_set)}")

    bgg_dict = obtener_top_solo_bgg()
    print(f"Juegos Top Solo BGG cargados: {len(bgg_dict)}")

    alertas = revisar_ofertas(misut_set, bgg_dict, enviados, cache)
    print(f"Nuevas alertas encontradas: {len(alertas)}")

    for titulo, titulo_orig, link, motivo in alertas:
        linea_orig = f"🌐 Original: {titulo_orig.title()}\n" if titulo_orig and titulo_orig != normalizar(titulo) else ""
        mensaje = (
            f"🎲 [PRUEBA] ¡Chollo en español!\n\n"
            f"📦 {titulo}\n"
            f"{linea_orig}"
            f"🏆 Entra por: {motivo}\n"
            f"🔗 {link}"
        )
        enviar_telegram(mensaje)

    with open(ARCHIVO_HISTORIAL, "w", encoding="utf-8") as f:
        json.dump(list(enviados), f, indent=2)

    with open(ARCHIVO_CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False)

if __name__ == "__main__":
    main()
