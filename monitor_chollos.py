import json
import os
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
    for tarjeta in soup.select("article, .offer-card, .post"):
        enlace_tag = tarjeta.find("a", href=True)
        if not enlace_tag:
            continue
        link = enlace_tag["href"]
        if not link.startswith("http"):
            link = "https://t0n3chollos.es" + link
        if link in enviados:
            continue
        texto_tarjeta = tarjeta.get_text(" ", strip=True)
        if "agotada" in normalizar(texto_tarjeta) or es_idioma_extranjero(texto_tarjeta):
            continue
        titulo_oferta = normalizar(enlace_tag.get_text(strip=True))
        for juego in sobresalientes:
            if juego in titulo_oferta:
                nuevas_alertas.append((enlace_tag.get_text(strip=True), link))
                enviados.add(link)
                break
    return nuevas_alertas

def enviar_telegram(mensaje):
    url = f"https://telegram.org{TELEGRAM_TOKEN}/sendMessage"
    requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": mensaje})

def main():
    if os.path.exists(ARCHIVO_HISTORIAL):
        with open(ARCHIVO_HISTORIAL, "r", encoding="utf-8") as f:
            enviados = set(json.load(f))
    else:
        enviados = set()

    sobresalientes = obtener_sobresalientes()
    alertas = revisar_ofertas(sobresalientes, enviados)

    for titulo, link in alertas:
        enviar_telegram(f"🎲 ¡Chollo Sobresaliente en español!\n\n{titulo}\n🔗 {link}")

    with open(ARCHIVO_HISTORIAL, "w", encoding="utf-8") as f:
        json.dump(list(enviados), f, indent=2)

if __name__ == "__main__":
    main()
