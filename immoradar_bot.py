import os
import re
import json
from datetime import datetime
import requests
from bs4 import BeautifulSoup

# ==========================================
# KONFIGURATION & FILTER AUS WORKFLOW
# ==========================================
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

SCAN_REGION = os.environ.get("SCAN_REGION", "alle").strip().lower()
SCAN_TYP = os.environ.get("SCAN_TYP", "alle").strip().lower()
SCAN_MAX_PREIS = int(float(os.environ.get("SCAN_MAX_PREIS", "350000") or 350000))
SCAN_MIN_RENDITE = float(os.environ.get("SCAN_MIN_RENDITE", "0") or 0)
SCAN_SUCHE = os.environ.get("SCAN_SUCHE", "").strip().lower()
SCAN_LIMIT = int(os.environ.get("SCAN_LIMIT", "10") or 10)
SEND_TELEGRAM = os.environ.get("SEND_TELEGRAM", "true").strip().lower() == "true"

VERLAUF_DATEI = "angebote_verlauf.json"
HEUTE_DATEI = "angebote.json"
GESAMT_DATEI = "angebote_gesamt.json"

SUCH_URLS = [
    ("Dillingen (ETW)", "dillingen", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/dillingen-donau/c196l7063r20"),
    ("Günzburg (ETW)", "günzburg", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/guenzburg/c196l7024r20"),
    ("Donauwörth (ETW)", "donauwörth", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/donauwoerth/c196l6998r20"),
    ("Augsburg (ETW)", "augsburg", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/augsburg/c196l7518r20"),
    ("Neu-Ulm (ETW)", "neu-ulm", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/neu-ulm/c196l7051r20"),
    ("Ulm (ETW)", "ulm", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/ulm/c196l9341r20"),
    ("Dillingen (Haus)", "dillingen", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/dillingen-donau/c208l7063r20"),
    ("Günzburg (Haus)", "günzburg", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/guenzburg/c208l7024r20"),
    ("Donauwörth (Haus)", "donauwörth", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/donauwoerth/c208l6998r20"),
    ("Augsburg (Haus)", "augsburg", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/augsburg/c208l7518r20"),
    ("Neu-Ulm (Haus)", "neu-ulm", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/neu-ulm/c208l7051r20"),
    ("Ulm (Haus)", "ulm", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/ulm/c208l9341r20"),
]

# Exakte Zuordnung: Welche Orte gehören zu welcher Region?
REGION_ORTE = {
    "dillingen": ["dillingen", "lauingen", "höchstädt", "wertingen", "gundelfingen", "bissingen", "wittislingen", "holzheim", "glött"],
    "günzburg": ["günzburg", "guenzburg", "leipheim", "krumbach", "burgau", "ichenhausen", "jettingen"],
    "donauwörth": ["donauwörth", "donauwoerth", "nördlingen", "noerdlingen", "rain", "monheim", "wemding", "harburg"],
    "augsburg": ["augsburg", "friedberg", "gersthofen", "stadtbergen", "neusaess", "neusäß", "königsbrunn", "bobingen"],
    "neu-ulm": ["neu-ulm", "senden", "weißenhorn", "weissenhorn", "vöhringen", "illertissen"],
    "ulm": ["ulm", "blaustein", "erbach", "langenau"],
}

MIETSPIEGEL = {
    "dillingen": 9.80, "lauingen": 9.50, "günzburg": 11.50, "guenzburg": 11.50,
    "leipheim": 10.90, "krumbach": 9.90, "donauwörth": 10.80, "donauwoerth": 10.80,
    "nördlingen": 9.90, "augsburg": 12.80, "neu-ulm": 12.50, "ulm": 13.00,
    "default": 10.50
}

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

    for label, region_key, typ_key, url in SUCH_URLS:
        if SCAN_REGION not in ("", "alle") and SCAN_REGION != region_key:
            continue
        if SCAN_TYP not in ("", "alle") and SCAN_TYP != typ_key:
            continue

        erlaubte_fuer_region = REGION_ORTE[region_key]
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
        anzeigen_links = soup.select('a[href*="/s-anzeige/"]')
        print(f"  -> {len(anzeigen_links)} Anzeigen-Links gefunden")

        dropped_kw = 0
        dropped_suche = 0
        dropped_preis = 0
        dropped_rendite = 0

        for link_tag in anzeigen_links:
            href = link_tag.get("href", "")
            if not href or "/s-anzeige/" not in href:
                continue

            voll_link = f"https://www.kleinanzeigen.de{href}" if href.startswith("/") else href
            voll_link = voll_link.split("?")[0]
            if voll_link in gesehene_links:
                continue

            titel = link_tag.get_text(" ", strip=True)
            if len(titel) < 10:
                continue

            karte = link_tag.find_parent(["article", "li", "div"])
            if not karte:
                continue
            karte_text = karte.get_text(" ", strip=True)

            # Preis-Suche etwas großzügiger (bis zu zwei Ebenen höher schauen, falls € fehlt)
            if "€" not in karte_text and karte.parent:
                karte = karte.parent
                karte_text = karte.get_text(" ", strip=True)
            if "€" not in karte_text and karte.parent:
                karte = karte.parent
                karte_text = karte.get_text(" ", strip=True)

            gesamt_text = f"{titel} {karte_text}".lower()

            if any(kw in gesamt_text for kw in AUSSCHLUSS_KEYWORDS):
                dropped_kw += 1
                continue

            if SCAN_SUCHE and SCAN_SUCHE not in gesamt_text:
                dropped_suche += 1
                continue

            # Ort erkennen – mit Fallback auf die bereits gezielt abgefragte Region
            gefundener_ort = None
            for ort_name in erlaubte_fuer_region:
                if ort_name in gesamt_text:
                    gefundener_ort = ort_name.capitalize()
                    break
            if not gefundener_ort:
                gefundener_ort = region_key.capitalize()

            preis = extrahiere_preis(karte_text)
            if not preis or preis > SCAN_MAX_PREIS:
                dropped_preis += 1
                continue

            flaeche = extrahiere_flaeche(gesamt_text)
            rendite = schaetze_rendite(preis, flaeche, gesamt_text)
            if rendite < SCAN_MIN_RENDITE:
                dropped_rendite += 1
                continue

            gesehene_links.add(voll_link)
            angebote.append({
                "titel": titel[:90],
                "region": label,
                "region_key": region_key,
                "typ": typ_key,
                "ort": gefundener_ort,
                "preis": preis,
                "flaeche_qm": flaeche,
                "rendite_prozent": rendite,
                "link": voll_link,
                "datum": datetime.now().strftime("%Y-%m-%d %H:%M")
            })

        print(
            f"  -> Gefiltert bei {label}: kw={dropped_kw}, suche={dropped_suche}, "
            f"preis/kein_eur={dropped_preis}, rendite={dropped_rendite}"
        )

    return angebote


def lade_verlauf():
    if not os.path.exists(VERLAUF_DATEI):
        return []
    try:
        with open(VERLAUF_DATEI, "r", encoding="utf-8") as f:
            daten = json.load(f)
            return daten if isinstance(daten, list) else []
    except Exception:
        return []


def aktualisiere_verlauf(neue_angebote):
    verlauf = lade_verlauf()
    index_nach_link = {eintrag.get("link"): eintrag for eintrag in verlauf if eintrag.get("link")}
    for item in neue_angebote:
        link = item.get("link")
        if not link:
            continue
        if link in index_nach_link:
            erster_tag = index_nach_link[link].get("erstmal_gesehen", item.get("datum", "")[:10])
            kopie = dict(item)
            kopie["erstmal_gesehen"] = erster_tag
            index_nach_link[link] = kopie
        else:
            kopie = dict(item)
            kopie["erstmal_gesehen"] = item.get("datum", "")[:10]
            index_nach_link[link] = kopie

    aktualisiert = list(index_nach_link.values())
    with open(VERLAUF_DATEI, "w", encoding="utf-8") as f:
        json.dump(aktualisiert, f, ensure_ascii=False, indent=2)
    return aktualisiert


def sortiere_top(liste, limit):
    return sorted(
        liste,
        key=lambda x: (
            x.get("rendite_prozent") or 0.0,
            -(x.get("preis") or 999999999),
        ),
        reverse=True,
    )[:limit]


def sende_telegram(top_angebote):
    if not SEND_TELEGRAM:
        print("Telegram-Versand für diesen Live-Scan übersprungen.")
        return

    if not top_angebote:
        nachricht = "ℹ️ *ImmoRadar Schwaben:* Keine passenden Angebote für deine Filter gefunden."
    else:
        nachricht = f"🏠 *ImmoRadar Schwaben – Deine Top {len(top_angebote)}:*\n\n"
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
    print(
        f"Starte Scan (Region={SCAN_REGION}, Typ={SCAN_TYP}, MaxPreis={SCAN_MAX_PREIS}, "
        f"MinRendite={SCAN_MIN_RENDITE}, Suche='{SCAN_SUCHE}', Limit={SCAN_LIMIT})"
    )
    alle_treffer = hole_kleinanzeigen()

    verlauf = aktualisiere_verlauf(alle_treffer)
    top_heute = sortiere_top(alle_treffer, SCAN_LIMIT)
    top_gesamt = sortiere_top(verlauf, 10)

    with open(HEUTE_DATEI, "w", encoding="utf-8") as f:
        json.dump(top_heute, f, ensure_ascii=False, indent=2)

    with open(GESAMT_DATEI, "w", encoding="utf-8") as f:
        json.dump(top_gesamt, f, ensure_ascii=False, indent=2)

    print(f"Letzter Scan: {len(top_heute)} Treffer | Gesamt: {len(top_gesamt)} | Verlauf: {len(verlauf)}")
    sende_telegram(top_heute)
