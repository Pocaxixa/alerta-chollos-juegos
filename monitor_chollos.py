import json
import os
import re
import requests
from bs4 import BeautifulSoup
from unidecode import unidecode

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
ARCHIVO_HISTORIAL = "ofertas_enviadas.json"

PALABRAS_IDIOMA_EXCLUIDAS = [
    "aleman", "ingles", "frances", "italiano", "portugues",
    "german", "english", "french", "italian", "edicion en", "version en"
]

def normalizar(texto):
    return unidecode(texto).lower().strip()

def obtener_sobresalientes():
    url = "https://misutmeeple.com"
    resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    soup = BeautifulSoup(resp.text, "html.parser")
    sobresalientes = set()
    for fila in soup.select("table tr"):
        texto_fila = normalizar(fila.get_text(" ", strip=True))
        if "sobresaliente" in texto_fila:
            celdas = fila.find_all("td")
            if celdas:
                titulo = normalizar(celdas[0].get_text(strip=True))
                if len(titulo) > 2:
                    sobresalientes.add(titulo)
    return sobresalientes

def es_idioma_extranjero(texto_completo):
    texto_norm = normalizar(texto_completo)
    return any(palabra in texto_norm for palabra in PALABRAS_IDIOMA_EXCLUIDAS)

def revisar_ofertas(sobresalientes, enviados):
    url = "https://t0n3chollos.es"
    resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    soup = BeautifulSoup(resp.text, "html.parser")
    nuevas_alertas = []

    # Buscamos todos los enlaces directos a ofertas o juegos en la página
    for enlace_tag in soup.find_all("a", href=re.compile(r"/(oferta|juego)/")):
        link = enlace_tag["href"]
        if not link.startswith("http"):
            link = "https://t0n3chollos.es" + link

        if link in enviados:
            continue

        titulo_raw = enlace_tag.get_text(strip=True)
        if not titulo_raw or titulo_raw.lower() in ["ver ficha", "abrir oferta", "ir"]:
            continue

        # Subimos al contenedor padre de la tarjeta para revisar el idioma
        contenedor = enlace_tag.find_parent(["article", "div", "li"])
        texto_contenedor = contenedor.get_text(" ", strip=True) if contenedor else titulo_raw

        if es_idioma_extranjero(texto_contenedor):
            continue

        titulo_norm = normalizar(titulo_raw)
        # Limpiamos estrellas y puntuaciones tipo "★ 7,52" que van pegadas al título
        titulo_limpio = re.sub(r"★.*$", "", titulo_norm).strip()

        for juego in sobresalientes:
            # Coincidencia exacta o como palabra completa al inicio del título
            if juego == titulo_limpio or titulo_limpio.startswith(juego + " ") or titulo_limpio.startswith(juego + ":"):
                nuevas_alertas.append((titulo_raw, link))
                enviados.add(link)
                break

    return nuevas_alertas

def enviar_telegram(mensaje):
    url = f"https://telegram.org{TELEGRAM_TOKEN}/sendMessage"
    resp = requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": mensaje})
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
