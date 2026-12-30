"""Verzamelt nieuws uit RSS/Atom-feeds, filtert op profiel.json en schrijft feed.xml."""
import json, re, sys, html, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime, format_datetime

ATOM = "{http://www.w3.org/2005/Atom}"
STOP = set("the a an and or of to in on for with is are be it its this that new now from at as by after "
           "de het een en of van op in voor met is zijn dat die nu nieuwe na bij aan".split())


BRONNEN = {
    "nrc.nl": ("NRC", "https://www.nrc.nl"),
    "volkskrant.nl": ("de Volkskrant", "https://www.volkskrant.nl"),
    "www.ad.nl": ("AD", "https://www.ad.nl"),
    "pcgamer.com": ("PC Gamer", "https://www.pcgamer.com"),
    "rockpapershotgun.com": ("Rock Paper Shotgun", "https://www.rockpapershotgun.com"),
    "tweakers": ("Tweakers", "https://tweakers.net"),
    "theverge.com": ("The Verge", "https://www.theverge.com"),
    "arstechnica": ("Ars Technica", "https://arstechnica.com"),
}


def bronvermelding(feed_url):
    return next((v for k, v in BRONNEN.items() if k in feed_url), (feed_url, feed_url))


def lees_datum(tekst):
    if not tekst:
        return None
    try:
        d = parsedate_to_datetime(tekst)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(tekst.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def lees_feed(data):
    root = ET.fromstring(data)
    for e in root.iter():
        if e.tag == "item":
            titel, link = e.findtext("title"), e.findtext("link")
            datum = e.findtext("pubDate")
        elif e.tag == ATOM + "entry":
            titel = e.findtext(ATOM + "title")
            links = e.findall(ATOM + "link")
            link = next((l.get("href") for l in links if l.get("rel", "alternate") == "alternate"), None)
            datum = e.findtext(ATOM + "published") or e.findtext(ATOM + "updated")
        else:
            continue
        datum = lees_datum(datum)
        if titel and link and datum and link.strip().startswith("http"):
            yield {"titel": html.unescape(titel).strip(), "link": link.strip(), "datum": datum}


def bevat(titel, woorden):
    return any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", titel, re.I) for w in woorden)


def eindigt_op(titel, woorden):
    """Herkent ook samenstellingen zoals 'hitserie' en 'theaterconcert'."""
    return any(re.search(re.escape(w) + r"(?!\w)", titel, re.I) for w in woorden)


def kernwoorden(titel):
    return {w for w in re.findall(r"\w+", titel.lower()) if len(w) > 1 and w not in STOP}


def zelfde(a, b):
    x, y = kernwoorden(a), kernwoorden(b)
    gedeeld = len(x & y)
    return gedeeld >= 3 and gedeeld / min(len(x), len(y)) >= 0.5


def kies(berichten, profiel):
    gekozen = []
    for b in sorted(berichten, key=lambda b: b["datum"]):
        if bevat(b["titel"], profiel["negeer"]) or any(zelfde(b["titel"], k["titel"]) for k in gekozen):
            continue
        bronnen = {a["bron"] for a in berichten if a["groep"] == b["groep"] and zelfde(a["titel"], b["titel"])}
        for naam, c in profiel["categorieen"].items():
            if c["groep"] != b["groep"] or bevat(b["titel"], c.get("niet", [])):
                continue
            past = not c["onderwerp"] or bevat(b["titel"], c["onderwerp"])
            belangrijk = len(bronnen) >= 2 or bevat(b["titel"], c["groot"])
            if bevat(b["titel"], c["altijd"]) or eindigt_op(b["titel"], c.get("samengesteld", [])) or (past and belangrijk):
                gekozen.append({**b, "categorie": naam})
                break
    return gekozen


def oude_berichten(pad):
    try:
        root = ET.parse(pad).getroot()
    except (FileNotFoundError, ET.ParseError):
        return []
    uit = []
    for e in root.iter("item"):
        if (e.findtext("guid") or "").startswith("test-"):
            continue
        bron = e.find("source")
        uit.append({"krant": None if bron is None else (bron.text, bron.get("url")),
                    "titel": e.findtext("title").split("] ", 1)[-1], "link": e.findtext("link"),
                    "datum": lees_datum(e.findtext("pubDate")), "categorie": e.findtext("category")})
    return uit


def schrijf(berichten, pad):
    rss = ET.Element("rss", version="2.0")
    kanaal = ET.SubElement(rss, "channel")
    for tag, tekst in (("title", "Mijn nieuwsfeed"), ("link", "https://github.com/"),
                       ("description", "Persoonlijke selectie"), ("language", "nl")):
        ET.SubElement(kanaal, tag).text = tekst
    for b in sorted(berichten, key=lambda b: b["datum"], reverse=True):
        item = ET.SubElement(kanaal, "item")
        ET.SubElement(item, "title").text = f"[{b['categorie']}] {b['titel']}"
        ET.SubElement(item, "link").text = b["link"]
        ET.SubElement(item, "guid", isPermaLink="false").text = "cul-" + b["link"]
        if b.get("krant"):
            ET.SubElement(item, "source", url=b["krant"][1]).text = b["krant"][0]
        ET.SubElement(item, "pubDate").text = format_datetime(b["datum"])
        ET.SubElement(item, "category").text = b["categorie"]
    ET.indent(rss)
    ET.ElementTree(rss).write(pad, encoding="utf-8", xml_declaration=True)


def haal_op(url):
    verzoek = urllib.request.Request(url, headers={"User-Agent": "persoonlijke-nieuwsfeed/1.0"})
    with urllib.request.urlopen(verzoek, timeout=30) as r:
        return r.read()


def main(haal=haal_op, pad="feed.xml"):
    with open("profiel.json", encoding="utf-8") as f:
        profiel = json.load(f)
    nu = datetime.now(timezone.utc)
    berichten, gelukt = [], 0
    for groep, urls in profiel["feeds"].items():
        for url in urls:
            try:
                nieuw = [b for b in lees_feed(haal(url))
                         if nu - b["datum"] <= timedelta(days=profiel["max_leeftijd_dagen"])]
                print(f"OK    {len(nieuw):3d} recente berichten  {url}")
                gelukt += 1
                berichten += [{**b, "groep": groep, "bron": url, "krant": bronvermelding(url)} for b in nieuw]
            except Exception as fout:
                print(f"FOUT  {url}: {fout}")
    if not gelukt:
        sys.exit("Geen enkele feed bereikbaar; feed.xml blijft ongewijzigd.")
    oud = [b for b in oude_berichten(pad) if nu - b["datum"] <= timedelta(days=profiel["bewaar_dagen"])]
    nieuw = [b for b in kies(berichten, profiel)
             if not any(b["link"] == o["link"] or zelfde(b["titel"], o["titel"]) for o in oud)]
    in_feed = {b["link"] for b in oud + nieuw}
    print("\nAFGEWEZEN (of dubbel):")
    for b in sorted(berichten, key=lambda b: (b["groep"], b["bron"])):
        if b["link"] not in in_feed:
            print(f"  - {b['groep']} | {b['krant'][0]} | {b['titel']}")
    print()
    schrijf(oud + nieuw, pad)
    print(f"{len(nieuw)} nieuwe berichten, {len(oud) + len(nieuw)} in de feed")


if __name__ == "__main__":
    main()
