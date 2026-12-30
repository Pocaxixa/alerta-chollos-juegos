
import json
import os
import re
import time
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup
from unidecode import unidecode

def obtener_variable_obligatoria(nombre):
    valor = os.environ.get(nombre)
    if not valor:
        raise RuntimeError(f"Falta la variable de entorno obligatoria: {nombre}")
    return valor

TELEGRAM_TOKEN = obtener_variable_obligatoria("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = obtener_variable_obligatoria("TELEGRAM_CHAT_ID")
ARCHIVO_HISTORIAL = "ofertas_enviadas.json"
ARCHIVO_CACHE = "cache_titulos_bgg.json"
BGG_TOKEN = obtener_variable_obligatoria("BGG_TOKEN")
URL_BGG_GEEKLIST = "https://boardgamegeek.com/xmlapi/geeklist/387123"

URL_MISUT = "https://misutmeeple.com/resenas-list/"
URL_TONE = "https://t0n3chollos.es/categoria/juegos-de-mesa"
URL_OFERTAS_JDM = "https://www.ofertasjuegosdemesa.com/rebajas/"
URL_TELEGRAM = "https://api." + f"telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

PALABRAS_IDIOMA_EXCLUIDAS = [
    "aleman", "ingles", "frances", "italiano", "portugues",
    "german", "english", "french", "italian", "edicion en", "version en",
    "importacion", "version importada"
]

def normalizar(texto):
    return unidecode(texto).lower().strip()

def obtener_respuesta(url, **kwargs):
    resp = requests.get(url, **kwargs)
    resp.raise_for_status()
    return resp

def obtener_sobresalientes_misut():
    try:
        resp = obtener_respuesta(URL_MISUT, headers=HEADERS, timeout=20)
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
    except requests.RequestException as e:
        print(f"Error obteniendo Misut Meeple: {e}")
        return set()

def obtener_top_solo_bgg():
    headers_bgg = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Authorization": f"Bearer {BGG_TOKEN}"
    }
    try:
        resp = obtener_respuesta(URL_BGG_GEEKLIST, headers=headers_bgg, timeout=25)
        print("Estado BGG Geeklist:", resp.status_code)
        top_solo = {}
        root = ET.fromstring(resp.content)
        items = root.findall("item")

        for indice, item in enumerate(items):
            nombre_juego = item.attrib.get("objectname", "")
            if not nombre_juego:
                continue

            match_num = re.match(r"^#?(\d+)[\.\-\)\:]\s*(.+)$", nombre_juego.strip())
            if match_num:
                puesto = int(match_num.group(1))
                nombre_limpio = match_num.group(2)
            else:
                puesto = indice + 1
                nombre_limpio = nombre_juego

            titulo_norm = normalizar(nombre_limpio)
            if len(titulo_norm) > 2 and titulo_norm not in top_solo:
                top_solo[titulo_norm] = puesto

        return top_solo
    except (requests.RequestException, ET.ParseError) as e:
        print(f"Error obteniendo BGG Geeklist: {e}")
        return {}

def es_idioma_extranjero(texto_completo):
    texto_norm = normalizar(texto_completo)
    return any(palabra in texto_norm for palabra in PALABRAS_IDIOMA_EXCLUIDAS)

def obtener_titulo_original_tone(link_oferta, cache):
    if "t0n3chollos.es" not in link_oferta:
        return ""
    if link_oferta in cache:
        if cache[link_oferta]:
            return cache[link_oferta]
        del cache[link_oferta]

    try:
        time.sleep(0.6)  # Pausa breve para no saturar t0n3 Chollos
        resp = obtener_respuesta(link_oferta, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(resp.text, "html.parser")
        texto_pagina = soup.get_text("\n", strip=True)

        match = re.search(r"T[íi]tulo original\s*\n+\s*([^\n]+)", texto_pagina, re.IGNORECASE)
        if match:
            titulo_orig = normalizar(match.group(1))
            if titulo_orig:
                cache[link_oferta] = titulo_orig
                return titulo_orig
    except requests.RequestException as e:
        print(f"Error leyendo ficha {link_oferta}: {e}")

    return ""

def coincide_titulo(juego_lista, titulo_oferta):
    if not titulo_oferta or len(titulo_oferta) < 3:
        return False
    return (
        juego_lista == titulo_oferta
        or titulo_oferta.startswith(juego_lista + " ")
        or titulo_oferta.startswith(juego_lista + ":")
    )

def extraer_ofertas_tone(soup):
    ofertas = []
    enlaces = soup.find_all("a", href=re.compile(r"/(oferta|juego)/"))
    for enlace_tag in enlaces:
        link = enlace_tag["href"]
        if not link.startswith("http"):
            link = "https://t0n3chollos.es" + link

        titulo_raw = enlace_tag.get_text(strip=True)
        if not titulo_raw or titulo_raw.lower() in ["ver ficha", "abrir oferta", "ir", "abrir ficha"]:
            continue

        contenedor = enlace_tag.find_parent(["article", "div", "li"])
        texto_contenedor = contenedor.get_text(" ", strip=True) if contenedor else titulo_raw
        ofertas.append((titulo_raw, link, texto_contenedor))
    return ofertas

def extraer_ofertas_jdm(soup):
    ofertas = []
    # Escaneamos los enlaces <a> en la página de rebajas de JDM
    for enlace_tag in soup.find_all("a", href=True):
        link = enlace_tag["href"]
        if not link or link.startswith("#") or link.startswith("javascript:"):
            continue

        if not link.startswith("http"):
            link = "https://www.ofertasjuegosdemesa.com" + link

        # Descartamos menús, redes sociales y pies de página
        if any(x in link for x in ["/tiendas/", "/contacto", "twitter.com", "x.com", "t.me", "facebook.com", "mailto:"]):
            continue

        titulo_raw = enlace_tag.get_text(strip=True)
        if not titulo_raw or len(titulo_raw) < 3 or titulo_raw.lower() in [
            "ver oferta", "comprar", "ir a la oferta", "ofertas juegos de mesa",
            "síguenos", "telegram", "contacto", "actualizadohace 3 horas", "saltar al contenido principal"
        ]:
            continue

        contenedor = enlace_tag.find_parent(["tr", "article", "div", "li"])
        texto_contenedor = contenedor.get_text(" ", strip=True) if contenedor else titulo_raw
        ofertas.append((titulo_raw, link, texto_contenedor))
    return ofertas

def revisar_ofertas(misut_set, bgg_dict, enviados, cache):
    todas_ofertas = []

    # 1. Obtenemos ofertas de t0n3 Chollos
    try:
        resp_tone = obtener_respuesta(URL_TONE, headers=HEADERS, timeout=20)
        print("Estado t0n3 Chollos:", resp_tone.status_code)
        soup_tone = BeautifulSoup(resp_tone.text, "html.parser")
        tone_list = extraer_ofertas_tone(soup_tone)
        print("Enlaces detectados en t0n3 Chollos:", len(tone_list))
        todas_ofertas.extend(tone_list)
    except requests.RequestException as e:
        print(f"Error obteniendo t0n3 Chollos: {e}")

    # 2. Obtenemos ofertas de OfertasJuegosDeMesa
    try:
        resp_jdm = obtener_respuesta(URL_OFERTAS_JDM, headers=HEADERS, timeout=20)
        print("Estado OfertasJuegosDeMesa:", resp_jdm.status_code)
        soup_jdm = BeautifulSoup(resp_jdm.text, "html.parser")
        jdm_list = extraer_ofertas_jdm(soup_jdm)
        print("Enlaces detectados en OfertasJuegosDeMesa:", len(jdm_list))
        todas_ofertas.extend(jdm_list)
    except requests.RequestException as e:
        print(f"Error obteniendo OfertasJuegosDeMesa: {e}")

    nuevas_alertas = []

    for titulo_raw, link, texto_contenedor in todas_ofertas:
        if link in enviados:
            continue

        # Descartamos ediciones en otros idiomas
        if es_idioma_extranjero(texto_contenedor):
            continue

        titulo_norm = normalizar(titulo_raw)
        titulo_limpio = re.sub(r"★.*$", "", titulo_norm).strip()

        # Título original en inglés (ficha t0n3)
        titulo_original = obtener_titulo_original_tone(link, cache)
        candidatos = {titulo_limpio}
        if titulo_original:
            candidatos.add(titulo_original)

        motivos = []

        # Comprobamos Misut Meeple
        for juego in misut_set:
            if any(coincide_titulo(juego, cand) for cand in candidatos):
                motivos.append("Sobresaliente Misut")
                break

        # Comprobamos BGG Top Solo Games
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
    try:
        resp = requests.post(
            URL_TELEGRAM,
            data={"chat_id": TELEGRAM_CHAT_ID, "text": mensaje},
            timeout=20
        )
        resp.raise_for_status()
        resultado = resp.json()
        if not resultado.get("ok"):
            raise RuntimeError(f"Telegram rechazó el mensaje: {resultado}")
        print("Respuesta Telegram:", resp.status_code, resultado)
    except (requests.RequestException, ValueError, RuntimeError) as e:
        print(f"Error enviando a Telegram: {e}")
        raise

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
            f"🎲 ¡Chollo en español!\n\n"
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
