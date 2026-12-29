import json
import os
import re
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup
from unidecode import unidecode

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
ARCHIVO_HISTORIAL = "ofertas_enviadas.json"

URL_MISUT = "https://misutmeeple.com" + "/resenas-list/"
URL_BGG_GEEKLIST = "https://boardgamegeek.com" + "/xmlapi/geeklist/387123"
URL_TONE = "https://t0n3chollos.es" + "/categoria/juegos-de-mesa"
URL_TELEGRAM = "https://api." + f"telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

PALABRAS_IDIOMA_EXCLUIDAS = [
    "aleman", "ingles", "frances", "italiano", "portugues",
    "german", "english", "french", "italian", "edicion en", "version en"
]

def normalizar(texto):
    return unidecode(texto).lower().strip()

def obtener_sobresalientes_misut():
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(URL_MISUT, headers=headers, timeout=20)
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
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(URL_BGG_GEEKLIST, headers=headers, timeout=25)
    print("Estado BGG Geeklist:", resp.status_code)
    top_solo = {}

    if resp.status_code != 200:
        return top_solo

    root = ET.fromstring(resp.content)
    # En una GeekList de BGG, cada etiqueta <item> es una entrada en orden (1 a 300)
    for posicion, item in enumerate(root.findall("item"), start=1):
        nombre_juego = item.attrib.get("objectname", "")
        if not nombre_juego:
            continue

        # A veces las listas llevan el puesto en el título o en el cuerpo, pero la posición
        # secuencial del <item> en esta GeekList corresponde al ranking (1 al 300).
        titulo_norm = normalizar(nombre_juego)
        # Limpiamos posibles prefijos tipo "1. " si el autor los puso en el nombre
        titulo_norm = re.sub(r"^\d+[\.\-\)]\s*", "", titulo_norm).strip()

        if len(titulo_norm) > 2 and titulo_norm not in top_solo:
            top_solo[titulo_norm] = posicion

    return top_solo

def es_idioma_extranjero(texto_completo):
    texto_norm = normalizar(texto_completo)
    return any(palabra in texto_norm for palabra in PALABRAS_IDIOMA_EXCLUIDAS)

def coincide_titulo(juego_lista, titulo_oferta):
    return (
        juego_lista == titulo_oferta
        or titulo_oferta.startswith(juego_lista + " ")
        or titulo_oferta.startswith(juego_lista + ":")
    )

def revisar_ofertas(misut_set, bgg_dict, enviados):
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(URL_TONE, headers=headers, timeout=20)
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
        if not titulo_raw or titulo_raw.lower() in ["ver ficha", "abrir oferta", "ir"]:
            continue

        contenedor = enlace_tag.find_parent(["article", "div", "li"])
        texto_contenedor = contenedor.get_text(" ", strip=True) if contenedor else titulo_raw

        if es_idioma_extranjero(texto_contenedor):
            continue

        titulo_norm = normalizar(titulo_raw)
        titulo_limpio = re.sub(r"★.*$", "", titulo_norm).strip()

        motivos = []

        # 1. Comprobamos Misut Meeple
        for juego in misut_set:
            if coincide_titulo(juego, titulo_limpio):
                motivos.append("Sobresaliente Misut")
                break

        # 2. Comprobamos BGG Top Solo Games
        for juego, puesto in bgg_dict.items():
            if coincide_titulo(juego, titulo_limpio):
                motivos.append(f"Top Solo Games (#{puesto})")
                break

        if motivos:
            motivo_texto = " + ".join(motivos)
            nuevas_alertas.append((titulo_raw, link, motivo_texto))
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

    misut_set = obtener_sobresalientes_misut()
    print(f"Juegos sobresalientes Misut cargados: {len(misut_set)}")

    bgg_dict = obtener_top_solo_bgg()
    print(f"Juegos Top Solo BGG cargados: {len(bgg_dict)}")

    alertas = revisar_ofertas(misut_set, bgg_dict, enviados)
    print(f"Nuevas alertas encontradas: {len(alertas)}")

    for titulo, link, motivo in alertas:
        mensaje = (
            f"🎲 [PRUEBA] ¡Chollo en español!\n\n"
            f"📦 {titulo}\n"
            f"🏆 Entra por: {motivo}\n"
            f"🔗 {link}"
        )
        enviar_telegram(mensaje)

    with open(ARCHIVO_HISTORIAL, "w", encoding="utf-8") as f:
        json.dump(list(enviados), f, indent=2)

if __name__ == "__main__":
    main()

