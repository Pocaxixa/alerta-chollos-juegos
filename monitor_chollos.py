import json
import os
import re
import requests
from bs4 import BeautifulSoup
from unidecode import unidecode

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
ARCHIVO_HISTORIAL = "ofertas_enviadas.json"

URL_MISUT = "https://misutmeeple.com" + "/resenas-list/"
URL_TONE = "https://t0n3chollos.es" + "/categoria/juegos-de-mesa"
URL_TELEGRAM = "https://api." + f"telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

PALABRAS_IDIOMA_EXCLUIDAS = [
    "aleman", "ingles", "frances", "italiano", "portugues",
    "german", "english", "french", "italian", "edicion en", "version en"
]

def normalizar(texto):
    return unidecode(texto).lower().strip()

def obtener_sobresalientes():
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(URL_MISUT, headers=headers, timeout=20)
    print("Estado Misut Meeple:", resp.status_code)
    soup = BeautifulSoup(resp.text, "html.parser")
    sobresalientes = set()

    # Método 1: Buscar elementos/imágenes con "Sobresaliente" (texto, alt o title)
    for elem in soup.find_all(["tr", "li", "div", "article"]):
        html_str = normalizar(str(elem))
        # Evitamos contenedores gigantes como el body entero
        if len(html_str) > 2500:
            continue
        if "sobresaliente" in html_str:
            # Buscamos el enlace principal a la reseña dentro de esa fila/bloque
            enlace = elem.find("a", href=re.compile(r"misutmeeple\.com/\d{4}/"))
            if enlace:
                titulo = enlace.get_text(strip=True)
                # Limpiamos prefijos habituales de Misut Meeple como "Reseña: "
                titulo = re.sub(r"^reseña:\s*", "", titulo, flags=re.IGNORECASE).strip()
                titulo_norm = normalizar(titulo)
                if len(titulo_norm) > 2:
                    sobresalientes.add(titulo_norm)

    return sobresalientes

def es_idioma_extranjero(texto_completo):
    texto_norm = normalizar(texto_completo)
    return any(palabra in texto_norm for palabra in PALABRAS_IDIOMA_EXCLUIDAS)

def revisar_ofertas(sobresalientes, enviados):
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

        for juego in sobresalientes:
            if juego == titulo_limpio or titulo_limpio.startswith(juego + " ") or titulo_limpio.startswith(juego + ":"):
                nuevas_alertas.append((titulo_raw, link))
                enviados.add(link)
                break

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

    sobresalientes = obtener_sobresalientes()
    print(f"Juegos sobresalientes cargados: {len(sobresalientes)}")

    alertas = revisar_ofertas(sobresalientes, enviados)
    print(f"Nuevas alertas encontradas: {len(alertas)}")

    for titulo, link in alertas:
        enviar_telegram(f"🎲 ¡Chollo Sobresaliente en español!\n\n{titulo}\n🔗 {link}")

    with open(ARCHIVO_HISTORIAL, "w", encoding="utf-8") as f:
        json.dump(list(enviados), f, indent=2)

if __name__ == "__main__":
    main()
