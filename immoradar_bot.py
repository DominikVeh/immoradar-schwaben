import imaplib
import email
from email.header import decode_header
import re
import json
import os
from datetime import datetime
import requests

# ==========================================
# KONFIGURATION (Wird sicher aus GitHub Secrets geladen)
# ==========================================
IMAP_SERVER = os.environ.get("IMAP_SERVER", "imap.gmail.com")
EMAIL_USER = os.environ["EMAIL_USER"]
EMAIL_PASS = os.environ["EMAIL_PASS"]

TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# Deine Ziel-Filter
MAX_KAUFPREIS = 350000
MIN_RENDITE = 4.0  # in %

# Regionaler Mietspiegel (grobe Schätzung €/m² kalt für automatische Vorab-Rendite)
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
    "noerdlingen": 9.90,
    "default": 10.00
}

# Ausschluss-Keywords ("Keine Schrottbuden")
AUSSCHLUSS_KEYWORDS = [
    "entkernung", "abriss", "sanierungsbedürftig", "stark renovierungsbedürftig",
    "kernsanierung", "schrott", "handwerkerobjekt", "abbruchobjekt",
    "erbbaurecht", "zwangsversteigerung", "teilungsversteigerung"
]

# Erlaubte Absender / Portale
PORTAL_DOMAINS = [
    "immobilienscout24.de", "immowelt.de", "kleinanzeigen.de",
    "vr-bank", "sparkasse", "von-poll", "immonet.de"
]


def extrahiere_text(msg):
    """Liest den reinen Text oder HTML-Inhalt einer E-Mail aus."""
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            cdispo = str(part.get("Content-Disposition"))
            if ctype in ["text/plain", "text/html"] and "attachment" not in cdispo:
                payload = part.get_payload(decode=True)
                if payload:
                    body += payload.decode("utf-8", errors="ignore") + "\n"
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            body = payload.decode("utf-8", errors="ignore")
    return body


def finde_inserat_link(text):
    """Sucht gezielt nach echten Direktlinks zu einzelnen Immobilien-Inseraten."""
    muster = [
        r'https?://(?:www\.)?immobilienscout24\.de/expose/\d+',
        r'https?://(?:www\.)?immowelt\.de/expose/[a-zA-Z0-9-]+',
        r'https?://(?:www\.)?kleinanzeigen\.de/s-anzeige/[^\s"<>]+',
        r'https?://(?:www\.)?immonet\.de/angebot/\d+',
        r'https?://(?:www\.)?[a-zA-Z0-9.-]*(?:sparkasse|vr-bank|von-poll)[a-zA-Z0-9.-]*/[^\s"<>]*immobili[^\s"<>]+'
    ]
    for pattern in muster:
        treffer = re.search(pattern, text)
        if treffer:
            return treffer.group(0).rstrip(".,;\"')")
    return None


def extrahiere_preis(text):
    """Findet den Kaufpreis im Text (z.B. '245.000 €')."""
    treffer = re.findall(r'(\d{2,3}(?:\.\d{3})+)\s*(?:€|EUR|Euro)', text)
    if treffer:
        preise = [int(p.replace(".", "")) for p in treffer if 30000 <= int(p.replace(".", "")) <= 2000000]
        return preise[0] if preise else None
    return None


def extrahiere_flaeche(text):
    """Findet die Wohnfläche in m²."""
    treffer = re.search(r'(\d{2,3}(?:[.,]\d{1,2})?)\s*(?:m²|qm|m2)', text, re.IGNORECASE)
    if treffer:
        val = float(treffer.group(1).replace(",", "."))
        if 20 <= val <= 450:
            return val
    return None


def schaetze_rendite(preis, flaeche, text_lower):
    """Berechnet eine erste Bruttorendite anhand der regionalen Vergleichsmiete."""
    if not preis or not flaeche:
        return 0.0
    miete_pro_qm = MIETSPIEGEL["default"]
    for ort, satz in MIETSPIEGEL.items():
        if ort in text_lower:
            miete_pro_qm = satz
            break
    jahreskaltmiete = flaeche * miete_pro_qm * 12
    return round((jahreskaltmiete / preis) * 100, 2)


def hole_angebote():
    """Verbindet sich per IMAP und liest ungelesene Suchauftrags-Mails aus."""
    angebote = []
    mail = imaplib.IMAP4_SSL(IMAP_SERVER)
    mail.login(EMAIL_USER, EMAIL_PASS)
    mail.select("inbox")

    status, messages = mail.search(None, "UNSEEN")
    if status != "OK":
        return []

    for num in messages[0].split():
        _, msg_data = mail.fetch(num, "(RFC822)")
        raw_email = msg_data[0][1]
        msg = email.message_from_bytes(raw_email)

        absender = str(msg.get("From", "")).lower()
        if not any(domain in absender for domain in PORTAL_DOMAINS):
            continue

        betreff, enc = decode_header(msg["Subject"])[0]
        if isinstance(betreff, bytes):
            betreff = betreff.decode(enc or "utf-8", errors="ignore")

        body = extrahiere_text(msg)
        gesamt_text = (betreff + " " + body).lower()

        # Schrottbuden-Filter
        if any(kw in gesamt_text for kw in AUSSCHLUSS_KEYWORDS):
            continue

        link = finde_inserat_link(body)
        if not link:
            continue

        preis = extrahiere_preis(betreff + " " + body)
        if preis and preis > MAX_KAUFPREIS:
            continue

        flaeche = extrahiere_flaeche(betreff + " " + body)
        rendite = schaetze_rendite(preis, flaeche, gesamt_text)

        angebote.append({
            "titel": betreff.strip()[:90],
            "preis": preis,
            "flaeche_qm": flaeche,
            "rendite_prozent": rendite,
            "link": link,
            "quelle": absender,
            "datum": datetime.now().strftime("%Y-%m-%d %H:%M")
        })

    mail.logout()
    # Sortiere nach höchster geschätzter Rendite und nimm die Top 3
    angebote.sort(key=lambda x: x["rendite_prozent"], reverse=True)
    return angebote[:3]


def sende_telegram(top_angebote):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or not top_angebote:
        return
    nachricht = "🏠 *ImmoRadar Schwaben – Deine Top 3 heute:*\n\n"
    for idx, item in enumerate(top_angebote, 1):
        preis_str = f"{item['preis']:,} €".replace(",", ".") if item["preis"] else "k. A."
        flaeche_str = f"{item['flaeche_qm']} m²" if item["flaeche_qm"] else "k. A."
        nachricht += (
            f"*{idx}. {item['titel']}*\n"
            f"💰 Preis: {preis_str} | 📐 {flaeche_str}\n"
            f"📈 Gesch. Rendite: {item['rendite_prozent']} %\n"
            f"🔗 [Direkt zum Inserat]({item['link']})\n\n"
        )
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    requests.post(url, data={
        "chat_id": TELEGRAM_CHAT_ID,
        "text": nachricht,
        "parse_mode": "Markdown",
        "disable_web_page_preview": False
    })


if __name__ == "__main__":
    print("Starte täglichen ImmoRadar-Scan...")
    top3 = hole_angebote()

    # Ergebnisse für deine Web-App als JSON speichern
    with open("angebote.json", "w", encoding="utf-8") as f:
        json.dump(top3, f, ensure_ascii=False, indent=2)

    if top3:
        print(f"{len(top3)} Top-Angebote gefunden und in angebote.json gespeichert:")
        for a in top3:
            print(f"- {a['titel']} ({a['rendite_prozent']} %) -> {a['link']}")
        sende_telegram(top3)
    else:
        print("Keine neuen passenden Angebote im Posteingang gefunden.")
