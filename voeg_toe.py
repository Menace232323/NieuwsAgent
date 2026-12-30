"""Voegt berichten uit een JSON-bestand toe aan feed.xml.

Gebruik: python3 voeg_toe.py nieuw.json
Formaat: [{"categorie": "Muziek", "titel": "...", "link": "https://...",
           "samenvatting": "...", "bron": "..."}]
Optioneel: "spotify" (link op https://open.spotify.com/) of "spotify_zoek" (zoekterm).
"""
import json, re, sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from urllib.parse import quote

CATEGORIEEN = {"Muziek", "Concerten", "Cabaret", "Films", "Series", "Boeken"}
CUL = "https://github.com/Menace232323/NieuwsAgent/ns"
ET.register_namespace("cul", CUL)


def sleutel(titel):
    titel = re.sub(r"^\[[^\]]*\]\s*", "", titel)
    return " ".join(re.findall(r"\w+", titel.lower()))


def main(invoer, pad="feed.xml", profiel="profiel.json"):
    with open(profiel, encoding="utf-8") as f:
        bewaar = timedelta(days=json.load(f)["bewaar_dagen"])
    with open(invoer, encoding="utf-8") as f:
        nieuw = json.load(f)
    nu = datetime.now(timezone.utc)

    rss = ET.Element("rss", version="2.0")
    kanaal = ET.SubElement(rss, "channel")
    for tag, tekst in (("title", "Mijn cultuurfeed"),
                       ("link", "https://github.com/Menace232323/NieuwsAgent"),
                       ("description", "Persoonlijke culturele selectie"), ("language", "nl")):
        ET.SubElement(kanaal, tag).text = tekst

    try:
        oud = [i for i in ET.parse(pad).getroot().iter("item")
               if nu - parsedate_to_datetime(i.findtext("pubDate")) <= bewaar]
    except FileNotFoundError:
        oud = []
    titels = {sleutel(i.findtext("title")) for i in oud}

    toegevoegd = []
    for b in nieuw:
        if b["categorie"] not in CATEGORIEEN or not b["link"].startswith("https://"):
            sys.exit(f"Ongeldig bericht: {b}")
        if sleutel(b["titel"]) in titels:
            continue
        titels.add(sleutel(b["titel"]))
        item = ET.Element("item")
        ET.SubElement(item, "title").text = f"[{b['categorie']}] {b['titel']}"
        ET.SubElement(item, "link").text = b["link"]
        ET.SubElement(item, "guid", isPermaLink="false").text = f"cul-{b['link']}#{sleutel(b['titel'])}"
        ET.SubElement(item, "description").text = f"{b['samenvatting']} (Bron: {b['bron']})"
        ET.SubElement(item, "source", url=b["link"]).text = b["bron"]
        spotify = b.get("spotify")
        if not spotify and b.get("spotify_zoek"):
            spotify = "https://open.spotify.com/search/" + quote(b["spotify_zoek"], safe="")
        if spotify:
            if not spotify.startswith("https://open.spotify.com/"):
                sys.exit(f"Ongeldige Spotify-link: {b}")
            ET.SubElement(item, f"{{{CUL}}}spotify").text = spotify
        ET.SubElement(item, "pubDate").text = format_datetime(nu)
        ET.SubElement(item, "category").text = b["categorie"]
        toegevoegd.append(item)

    kanaal.extend(toegevoegd + oud)
    ET.indent(rss)
    ET.ElementTree(rss).write(pad, encoding="utf-8", xml_declaration=True)
    print(f"{len(toegevoegd)} nieuw, {len(toegevoegd) + len(oud)} in de feed")


if __name__ == "__main__":
    main(sys.argv[1])
