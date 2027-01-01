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
SCAN_RADIUS = os.environ.get("SCAN_RADIUS", "20").strip()
SCAN_MAX_PREIS_RAW = os.environ.get("SCAN_MAX_PREIS", "").strip()
_max_preis_val = int(float(SCAN_MAX_PREIS_RAW)) if SCAN_MAX_PREIS_RAW else 0
SCAN_MAX_PREIS = _max_preis_val if _max_preis_val > 0 else None
SCAN_MIN_RENDITE = float(os.environ.get("SCAN_MIN_RENDITE", "0") or 0)
SCAN_SUCHE = os.environ.get("SCAN_SUCHE", "").strip().lower()
SCAN_LIMIT = int(os.environ.get("SCAN_LIMIT", "10") or 10)
SEND_TELEGRAM = os.environ.get("SEND_TELEGRAM", "true").strip().lower() == "true"

VERLAUF_DATEI = "angebote_verlauf.json"
HEUTE_DATEI = "angebote.json"
GESAMT_DATEI = "angebote_gesamt.json"

SUCH_BASIS_URLS = [
    ("Dillingen (ETW)", "dillingen", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/dillingen-%28donau%29/c196l7096"),
    ("Günzburg (ETW)", "günzburg", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/guenzburg/c196l6693"),
    ("Donauwörth (ETW)", "donauwörth", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/donauwoerth/c196l7145"),
    ("Augsburg (ETW)", "augsburg", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/augsburg/c196l7518"),
    ("Neu-Ulm (ETW)", "neu-ulm", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/neu-ulm/c196l6676"),
    ("Ulm (ETW)", "ulm", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/ulm/c196l9339"),
    ("München (ETW)", "münchen", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/muenchen/c196l6411"),
    ("Stuttgart (ETW)", "stuttgart", "etw", "https://www.kleinanzeigen.de/s-wohnung-kaufen/stuttgart/c196l9280"),
    ("Dillingen (Haus)", "dillingen", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/89407/c208l7106"),
    ("Günzburg (Haus)", "günzburg", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/guenzburg/c208l6693"),
    ("Donauwörth (Haus)", "donauwörth", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/donauwoerth/c208l7145"),
    ("Augsburg (Haus)", "augsburg", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/augsburg/c208l7518"),
    ("Neu-Ulm (Haus)", "neu-ulm", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/neu-ulm/c208l6676"),
    ("Ulm (Haus)", "ulm", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/ulm/c208l9339"),
    ("München (Haus)", "münchen", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/muenchen/c208l6411"),
    ("Stuttgart (Haus)", "stuttgart", "haus", "https://www.kleinanzeigen.de/s-haus-kaufen/stuttgart/c208l9280"),
]

# Hier kannst du direkte Angebotsseiten lokaler Makler (Off-Market/Exklusiv) eintragen:
# Format: ("Makler-Name", "region_key", "https://...")
MAKLER_URLS = [
    # Beispiel: ("Sparkasse Immobilien Dillingen", "dillingen", "https://..."),
]

ERLAUBTE_RADIEN = {"0", "5", "10", "15", "20", "30", "50", "100", "150", "200"}


def baue_url(basis_url: str) -> str:
    r = SCAN_RADIUS if SCAN_RADIUS in ERLAUBTE_RADIEN else "20"
    if r == "0":
        return basis_url
    return f"{basis_url}r{r}"


REGION_ORTE = {
    "dillingen": [
        "dillingen", "lauingen", "höchstädt", "hoechstaedt", "wertingen", "gundelfingen",
        "bissingen", "wittislingen", "holzheim", "glött", "gloett", "aislingen", "bachhagel",
        "binswangen", "buttenwiesen", "finningen", "haunsheim", "lauterbach", "lutzingen",
        "medlingen", "mödingen", "schwenningen", "syrgenstein", "villenbach", "zöschingen",
        "zusamaltheim", "89407", "89415", "89420", "89423", "89426", "89428", "86637"
    ],
    "günzburg": [
        "günzburg", "guenzburg", "leipheim", "krumbach", "burgau", "ichenhausen", "jettingen",
        "89312", "89340", "86381", "89335"
    ],
    "donauwörth": [
        "donauwörth", "donauwoerth", "nördlingen", "noerdlingen", "rain", "monheim",
        "wemding", "harburg", "86609", "86720", "86690"
    ],
    "augsburg": [
        "augsburg", "friedberg", "gersthofen", "stadtbergen", "neusaess", "neusäß",
        "königsbrunn", "koenigsbrunn", "bobingen", "86150", "86316", "86368", "86343"
    ],
    "neu-ulm": [
        "neu-ulm", "senden", "weißenhorn", "weissenhorn", "vöhringen", "voehringen",
        "illertissen", "89231", "89250", "89264", "89257"
    ],
    "ulm": [
        "ulm", "blaustein", "erbach", "langenau", "89073", "89134", "89155", "89129"
    ],
    "münchen": [
        "münchen", "muenchen", "dachau", "freising", "starnberg", "fürstenfeldbruck",
        "fuerstenfeldbruck", "germering", "unterhaching", "garching", "ottobrunn",
        "80331", "80333", "80335", "80336", "80337", "80339", "80469", "80538", "80539"
    ],
    "stuttgart": [
        "stuttgart", "esslingen", "böblingen", "boeblingen", "sindelfingen", "ludwigsburg",
        "fellbach", "waiblingen", "filderstadt", "leinfelden", "leonberg", "kornwestheim",
        "70173", "70174", "70176", "70178", "70182", "70184", "70190", "70191", "70193"
    ],
}

MIETSPIEGEL = {
    "dillingen": 9.80, "lauingen": 9.50, "günzburg": 11.50, "guenzburg": 11.50,
    "leipheim": 10.90, "krumbach": 9.90, "donauwörth": 10.80, "donauwoerth": 10.80,
    "nördlingen": 9.90, "augsburg": 12.80, "neu-ulm": 12.50, "ulm": 13.00,
    "münchen": 20.50, "muenchen": 20.50, "stuttgart": 15.80,
    "default": 10.50
}

AUSSCHLUSS_KEYWORDS = [
    "entkernung", "abriss", "sanierungsbedürftig", "stark renovierungsbedürftig",
    "kernsanierung", "schrott", "handwerkerobjekt", "abbruchobjekt"
]

MFH_KEYWORDS = [
    "mehrfamilienhaus", "mfh", "zweifamilienhaus", "dreifamilienhaus",
    "renditeobjekt", "zinshaus", "kapitalanlage"
]

VERSTEIGERUNG_KEYWORDS = [
    "zwangsversteigerung", "teilungsversteigerung", "versteigerung"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
}


def extrahiere_preis(text):
    treffer = re.findall(r'(\d{1,3}(?:\.\d{3})+|\d{5,7})\s*€', text)
    if treffer:
        zahl = int(treffer[0].replace(".", ""))
        if 1000 <= zahl <= 10000000:
            return zahl
    return None


def extrahiere_flaeche(text):
    treffer = re.search(r'(\d{2,4}(?:[.,]\d{1,2})?)\s*(?:m²|qm|m2)', text, re.IGNORECASE)
    if treffer:
        val = float(treffer.group(1).replace(",", "."))
        if val >= 15:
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

    for label, region_key, typ_key, basis_url in SUCH_BASIS_URLS:
        if SCAN_REGION not in ("", "alle") and SCAN_REGION != region_key:
            continue
        if SCAN_TYP == "mfh" and typ_key != "haus":
            continue
        elif SCAN_TYP not in ("", "alle", "mfh") and SCAN_TYP != typ_key:
            continue

        url = baue_url(basis_url)
        erlaubte_fuer_region = REGION_ORTE[region_key]
        print(f"Durchsuche {label} ({url}) ...")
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
            for _ in range(2):
                if "€" not in karte_text and karte.parent:
                    karte = karte.parent
                    karte_text = karte.get_text(" ", strip=True)

            gesamt_text = f"{titel} {karte_text}".lower()

            if any(kw in gesamt_text for kw in AUSSCHLUSS_KEYWORDS):
                continue
            if SCAN_SUCHE and SCAN_SUCHE not in gesamt_text:
                continue

            objekt_typ = typ_key
            if typ_key == "haus" and any(kw in gesamt_text for kw in MFH_KEYWORDS):
                objekt_typ = "mfh"
            if SCAN_TYP == "mfh" and objekt_typ != "mfh":
                continue

            ist_versteigerung = any(kw in gesamt_text for kw in VERSTEIGERUNG_KEYWORDS)

            gefundener_ort = None
            for ort_name in erlaubte_fuer_region:
                if ort_name in gesamt_text:
                    gefundener_ort = ort_name.capitalize()
                    break
            if not gefundener_ort:
                gefundener_ort = f"Raum {region_key.capitalize()}"

            preis = extrahiere_preis(karte_text)
            if SCAN_MAX_PREIS is not None and preis is not None and preis > SCAN_MAX_PREIS:
                continue

            flaeche = extrahiere_flaeche(gesamt_text)
            rendite = schaetze_rendite(preis, flaeche, gesamt_text)
            if SCAN_MIN_RENDITE > 0 and rendite < SCAN_MIN_RENDITE:
                continue

            gesehene_links.add(voll_link)
            angebote.append({
                "titel": titel[:90],
                "region": label,
                "region_key": region_key,
                "typ": objekt_typ,
                "ort": gefundener_ort,
                "preis": preis,
                "flaeche_qm": flaeche,
                "rendite_prozent": rendite,
                "ist_versteigerung": ist_versteigerung,
                "quelle": "Kleinanzeigen",
                "link": voll_link,
                "datum": datetime.now().strftime("%Y-%m-%d %H:%M")
            })

    return angebote


def hole_maklerseiten():
    angebote = []
    for name, region_key, url in MAKLER_URLS:
        if SCAN_REGION not in ("", "alle") and SCAN_REGION != region_key:
            continue
        print(f"Durchsuche Maklerseite {name} ({url}) ...")
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            if resp.status_code != 200:
                print(f"  -> Status {resp.status_code} bei {name}")
                continue
        except Exception as e:
            print(f"  -> Fehler bei {name}: {e}")
            continue

        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.select("a[href]"):
            titel = a.get_text(" ", strip=True)
            href = a.get("href", "")
            if len(titel) < 18 or not href:
                continue
            low = titel.lower()
            if not any(w in low for w in ("wohnung", "haus", "mehrfamilien", "einfamilien", "doppelhaus", "etw")):
                continue
            if any(kw in low for kw in AUSSCHLUSS_KEYWORDS):
                continue

            voll_link = requests.compat.urljoin(url, href)
            preis = extrahiere_preis(titel)
            flaeche = extrahiere_flaeche(titel)
            rendite = schaetze_rendite(preis, flaeche, low)
            typ = "mfh" if any(kw in low for kw in MFH_KEYWORDS) else ("haus" if "haus" in low else "etw")

            angebote.append({
                "titel": titel[:90],
                "region": name,
                "region_key": region_key,
                "typ": typ,
                "ort": f"Raum {region_key.capitalize()}",
                "preis": preis,
                "flaeche_qm": flaeche,
                "rendite_prozent": rendite,
                "ist_versteigerung": any(kw in low for kw in VERSTEIGERUNG_KEYWORDS),
                "quelle": "Makler",
                "link": voll_link,
                "datum": datetime.now().strftime("%Y-%m-%d %H:%M")
            })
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
        erster_tag = (
            index_nach_link[link].get("erstmal_gesehen", item.get("datum", "")[:10])
            if link in index_nach_link
            else item.get("datum", "")[:10]
        )
        kopie = dict(item)
        kopie["erstmal_gesehen"] = erster_tag
        index_nach_link[link] = kopie

    aktualisiert = list(index_nach_link.values())
    with open(VERLAUF_DATEI, "w", encoding="utf-8") as f:
        json.dump(aktualisiert, f, ensure_ascii=False, indent=2)
    return aktualisiert


def sortiere_top(liste, limit):
    return sorted(
        liste,
        key=lambda x: (x.get("rendite_prozent") or 0.0, -(x.get("preis") or 999999999)),
        reverse=True,
    )[:limit]


def sende_telegram(top_angebote):
    if not SEND_TELEGRAM:
        print("Telegram-Versand für diesen Live-Scan übersprungen.")
        return

    if not top_angebote:
        nachricht = "ℹ️ *ImmoRadar:* Keine passenden Angebote für deine Filter gefunden."
    else:
        nachricht = f"🏠 *ImmoRadar – Deine Top {len(top_angebote)}:*\n\n"
        for idx, item in enumerate(top_angebote, 1):
            preis_str = f"{item['preis']:,} €".replace(",", ".") if item.get("preis") else "VB / auf Anfrage"
            flaeche_str = f"{item['flaeche_qm']} m²" if item.get("flaeche_qm") else "k. A."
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
    print(f"Starte Scan (Region={SCAN_REGION}, Typ={SCAN_TYP}, Radius={SCAN_RADIUS}km, MaxPreis={SCAN_MAX_PREIS}, Limit={SCAN_LIMIT})")
    alle_treffer = hole_kleinanzeigen() + hole_maklerseiten()
    verlauf = aktualisiere_verlauf(alle_treffer)
    top_heute = sortiere_top(alle_treffer, SCAN_LIMIT)
    top_gesamt = sortiere_top(verlauf, 10)

    with open(HEUTE_DATEI, "w", encoding="utf-8") as f:
        json.dump(top_heute, f, ensure_ascii=False, indent=2)
    with open(GESAMT_DATEI, "w", encoding="utf-8") as f:
        json.dump(top_gesamt, f, ensure_ascii=False, indent=2)

    print(f"Letzter Scan: {len(top_heute)} Treffer | Gesamt: {len(top_gesamt)} | Verlauf: {len(verlauf)}")
    sende_telegram(top_heute)
