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
URL_TELEGRAM = "https://api." + f"telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

CANALES_TELEGRAM = [
    ("Mathom Ofertas", "https://t.me/s/Mathom_Ofertas"),
    ("t0n3 Chollos", "https://t.me/s/t0n3_chollos"),
    ("OfertasJuegosDeMesa", "https://t.me/s/ofertasjdemesa"),
    ("Maldito Games", "https://t.me/s/malditogames"),
]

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
        time.sleep(0.6)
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
    juego_norm = normalizar(juego_lista)
    oferta_norm = normalizar(titulo_oferta)
    if juego_norm == oferta_norm:
        return True
    patron = r"(?:^|[^\w])" + re.escape(juego_norm) + r"(?:[^\w]|$)"
    return bool(re.search(patron, oferta_norm))

def extraer_ofertas_telegram(soup, url_canal):
    ofertas = []
    mensajes = soup.find_all("div", class_=re.compile(r"tgme_widget_message\b"))

    for msg in mensajes:
        # 1. Extraemos título del encabezado reenviado (Forwarded from <Nombre>)
        forward_elem = msg.find("a", class_=re.compile(r"tgme_widget_message_forwardfrom_author"))
        if not forward_elem:
            forward_elem = msg.find("div", class_=re.compile(r"tgme_widget_message_forwardfrom"))
        forward_title = forward_elem.get_text(strip=True) if forward_elem else ""
        forward_title = re.sub(r"^forwarded from\s*", "", forward_title, flags=re.IGNORECASE).strip()

        # 2. Extraemos el texto del cuerpo del mensaje
        text_div = msg.find("div", class_=re.compile(r"tgme_widget_message_text"))
        if not text_div:
            continue

        for br in text_div.find_all("br"):
            br.replace_with("\n")

        lineas_texto = [l.strip() for l in text_div.get_text("\n").split("\n") if l.strip()]
        if not lineas_texto:
            continue

        # 3. Determinamos el título principal del post (Header reenvío o Primera línea del cuerpo)
        titulo_principal = forward_title
        ES_TITULO_GENERICO = lambda t: not t or len(t) < 3 or any(g in t.lower() for g in ["t0n3", "novedades", "recopilatorio", "chollos", "ofertas"])
        
        if ES_TITULO_GENERICO(titulo_principal):
            titulo_principal = lineas_texto[0]

        enlaces_texto = text_div.find_all("a", href=True)
        enlaces_encontrados = False

        for a_tag in enlaces_texto:
            link = a_tag["href"]
            if not link.startswith("http") or "t.me" in link or "telegram.org" in link:
                continue

            enlaces_encontrados = True
            anchor_text = a_tag.get_text(strip=True)

            # Si el enlace tiene un texto representativo lo usamos; si es genérico ("Ver oferta"), usamos el título principal
            es_anchor_generico = (
                not anchor_text 
                or len(anchor_text) < 3 
                or anchor_text.lower() in ["ver oferta", "comprar", "ir", "link", "chollo", "ver ficha", "abrir oferta", "oferta", "ver", "amazon", "tienda"]
                or anchor_text.startswith("http")
                or anchor_text.startswith("www.")
                or "amzn." in anchor_text
            )

            if not es_anchor_generico:
                titulo_raw = anchor_text
            else:
                titulo_raw = titulo_principal

            # Intentar afinar si la línea donde está el enlace especifica un juego concreto
            for l in lineas_texto:
                if anchor_text and anchor_text in l and len(l) > len(anchor_text) + 3:
                    if not any(g in l.lower() for g in ["ver oferta", "comprar", "enlace", "link"]):
                        titulo_raw = l
                        break

            texto_contenedor = f"{forward_title} {' '.join(lineas_texto)}"
            ofertas.append((titulo_raw, link, texto_contenedor))

        # Si el post no tiene enlaces externos
        if not enlaces_encontrados and lineas_texto:
            date_anchor = msg.find("a", class_=re.compile(r"tgme_widget_message_date"))
            if date_anchor and date_anchor.get("href"):
                link = date_anchor["href"]
                if not link.startswith("http"):
                    link = "https://t.me" + link
                texto_contenedor = f"{forward_title} {' '.join(lineas_texto)}"
                ofertas.append((titulo_principal, link, texto_contenedor))

    return ofertas

def revisar_ofertas(misut_set, bgg_dict, enviados, cache):
    todas_ofertas = []

    for nombre_canal, url_canal in CANALES_TELEGRAM:
        try:
            resp = obtener_respuesta(url_canal, headers=HEADERS, timeout=20)
            print(f"Estado {nombre_canal}: {resp.status_code}")
            soup = BeautifulSoup(resp.text, "html.parser")
            lista = extraer_ofertas_telegram(soup, url_canal)
            print(f"Ofertas detectadas en {nombre_canal}: {len(lista)}")
            todas_ofertas.extend(lista)
        except requests.RequestException as e:
            print(f"Error obteniendo {nombre_canal}: {e}")

    nuevas_alertas = []

    for titulo_raw, link, texto_contenedor in todas_ofertas:
        if link in enviados:
            continue

        if es_idioma_extranjero(texto_contenedor):
            continue

        titulo_norm = normalizar(titulo_raw)
        
        # Limpieza de emojis, números iniciales y corchetes
        titulo_limpio = re.sub(r"^[^\w\s]+", "", titulo_norm).strip()
        titulo_limpio = re.sub(r"^\\[.*?\\]\s*", "", titulo_limpio).strip()
        titulo_limpio = re.sub(r"^#?\d+[\.\-\)\:]\s*", "", titulo_limpio).strip()
        titulo_limpio = re.sub(r"★.*$", "", titulo_limpio).strip()

        titulo_original = obtener_titulo_original_tone(link, cache)
        candidatos = {titulo_limpio, titulo_norm}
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
