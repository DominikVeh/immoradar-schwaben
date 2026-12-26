import os
import re
import json
from datetime import datetime
import requests
from bs4 import BeautifulSoup

# ==========================================
# KONFIGURATION (aus GitHub Secrets)
# ==========================================
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

MAX_KAUFPREIS = 350000

# Kleinanzeigen-Such-URLs für deine 3 Landkreise (Eigentumswohnungen & Häuser zum Kauf)
SUCH_URLS = [
    ("Dillingen (ETW)", "https://www.kleinanzeigen.de/s-wohnung-kaufen/dillingen-donau/c196l7063r20"),
    ("Günzburg (ETW)", "https://www.kleinanzeigen.de/s-wohnung-kaufen/guenzburg/c196l7024r20"),
    ("Donauwörth (ETW)", "https://www.kleinanzeigen.de/s-wohnung-kaufen/donauwoerth/c196l6998r20"),
    ("Dillingen (Haus)", "https://www.kleinanzeigen.de/s-haus-kaufen/dillingen-donau/c208l7063r20"),
    ("Günzburg (Haus)", "https://www.kleinanzeigen.de/s-haus-kaufen/guenzburg/c208l7024r20"),
    ("Donauwörth (Haus)", "https://www.kleinanzeigen.de/s-haus-kaufen/donauwoerth/c208l6998r20"),
]

# Regionaler Mietspiegel (€/m² kalt) für automatische Vorab-Rendite
MIETSPIEGEL = {
    "dillingen": 9.80,
    "lauingen": 9.50,
    "günzburg": 11.50,
    "guenzburg": 11.50,
    "leipheim": 10.90,
    "krumbach": 9.90,
    "donauwörth": 10.80,
    "donauwoerth": 10.80,
    "nördlingen": 9.90,
    "default": 10.00
}

# "Keine Schrottbuden"-Filter
AUSSCHLUSS_KEYWORDS = [
    "entkernung", "abriss", "sanierungsbedürftig", "stark renovierungsbedürftig",
    "kernsanierung", "schrott", "handwerkerobjekt", "abbruchobjekt",
    "erbbaurecht", "zwangsversteigerung", "teilungsversteigerung", "suche"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
}


def extrahiere_preis(text):
    treffer = re.findall(r'(\d{1,3}(?:\.\d{3})+|\d{5,7})\s*€', text)
    if treffer:
        zahl = int(treffer[0].replace(".", ""))
        if 30000 <= zahl <= 2000000:
            return zahl
    return None


def extrahiere_flaeche(text):
    treffer = re.search(r'(\d{2,3}(?:[.,]\d{1,2})?)\s*(?:m²|qm|m2)', text, re.IGNORECASE)
    if treffer:
        val = float(treffer.group(1).replace(",", "."))
        if 20 <= val <= 450:
            return val
    return None


def schaetze_rendite(preis, flaeche, text_lower):
    if not preis or not flaeche:
        return 0.0
    miete_pro_qm = MIETSPIEGEL["default"]
    for ort, satz in MIETSPIEGEL.items():
        if ort in text_lower:
            miete_pro_qm = satz
            break
    jahreskaltmiete = flaeche * miete_pro_qm * 12
    return round((jahreskaltmiete / preis) * 100, 2)


def hole_kleinanzeigen():
    angebote = []
    gesehene_links = set()

    for label, url in SUCH_URLS:
        print(f"Durchsuche {label} ...")
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            if resp.status_code != 200:
                print(f"  -> Hinweis: Status {resp.status_code} bei {label}")
                continue
        except Exception as e:
            print(f"  -> Fehler bei {label}: {e}")
            continue

        soup = BeautifulSoup(resp.text, "html.parser")
        inserate = soup.select("article.aditem")
        print(f"  -> {len(inserate)} Inserate auf Seite gefunden (Länge HTML: {len(resp.text)})")

        for item in inserate:
            link_tag = item.select_one("a.ellipsis")
            if not link_tag or not link_tag.get("href"):
                continue

            href = link_tag["href"]
            voll_link = f"https://www.kleinanzeigen.de{href}" if href.startswith("/") else href
            if voll_link in gesehene_links:
                continue
            gesehene_links.add(voll_link)

            titel = link_tag.get_text(strip=True)
            beschreibung = item.select_one("p.aditem-main--middle--description")
            desc_text = beschreibung.get_text(" ", strip=True) if beschreibung else ""
            preis_tag = item.select_one("p.aditem-main--middle--price-shipping--price")
            preis_text = preis_tag.get_text(" ", strip=True) if preis_tag else ""
            ort_tag = item.select_one("div.aditem-main--top--left")
            ort_text = ort_tag.get_text(" ", strip=True) if ort_tag else ""

            gesamt_text = f"{titel} {desc_text} {ort_text}".lower()

            # Schrottbuden- & Suchgesuche-Filter
            if any(kw in gesamt_text for kw in AUSSCHLUSS_KEYWORDS):
                continue

            preis = extrahiere_preis(preis_text) or extrahiere_preis(gesamt_text)
            if not preis or preis > MAX_KAUFPREIS:
                continue

            flaeche = extrahiere_flaeche(gesamt_text)
            rendite = schaetze_rendite(preis, flaeche, gesamt_text)

            angebote.append({
                "titel": titel[:90],
                "region": label,
                "ort": ort_text,
                "preis": preis,
                "flaeche_qm": flaeche,
                "rendite_prozent": rendite,
                "link": voll_link,
                "datum": datetime.now().strftime("%Y-%m-%d %H:%M")
            })

    angebote.sort(key=lambda x: x["rendite_prozent"], reverse=True)
    return angebote[:3]


def sende_telegram(top_angebote):
    if not top_angebote:
        nachricht = "ℹ️ *ImmoRadar Schwaben:* Heute wurden keine passenden Kleinanzeigen-Angebote gefunden."
    else:
        nachricht = "🏠 *ImmoRadar Schwaben – Deine Top 3 (Kleinanzeigen):*\n\n"
        for idx, item in enumerate(top_angebote, 1):
            preis_str = f"{item['preis']:,} €".replace(",", ".")
            flaeche_str = f"{item['flaeche_qm']} m²" if item["flaeche_qm"] else "k. A."
            nachricht += (
                f"*{idx}. {item['titel']}*\n"
                f"📍 {item['ort']} ({item['region']})\n"
                f"💰 Preis: {preis_str} | 📐 {flaeche_str}\n"
                f"📈 Gesch. Rendite: {item['rendite_prozent']} %\n"
                f"🔗 [Direkt zum Inserat]({item['link']})\n\n"
            )

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    resp = requests.post(url, data={
        "chat_id": TELEGRAM_CHAT_ID,
        "text": nachricht,
        "parse_mode": "Markdown",
        "disable_web_page_preview": False
    })
    print("Telegram-Antwort:", resp.status_code, resp.text)


if __name__ == "__main__":
    print("Starte direkten Kleinanzeigen-Scan...")
    top3 = hole_kleinanzeigen()

    with open("angebote.json", "w", encoding="utf-8") as f:
        json.dump(top3, f, ensure_ascii=False, indent=2)

    print(f"{len(top3)} Top-Angebote gefunden.")
    for a in top3:
        print(f"- {a['titel']} | {a['preis']} € | {a['rendite_prozent']} % -> {a['link']}")

    sende_telegram(top3)
