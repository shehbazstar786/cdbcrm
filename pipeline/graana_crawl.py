"""Polite, cached, resumable Graana.com crawler for one Pakistani city (Lahore first).

usage: python graana_crawl.py lahore
  1. every sale and rent search page   -> out/<city>/graana_listings.json
  2. the area guide of every area seen -> out/<city>/graana_areas.json (coordinates)
  3. area guides for LDA scheme names found in Graana's area sitemap, so approved schemes without listings can be placed too

Pages are fetched through Firecrawl (set FIRECRAWL_API_KEY) with a plain request as the first try. Pages that answer
with a security check are skipped and listed, never worked around. Names and phone numbers in listings are not stored.
"""
import json
import pathlib
import re
import sys

import graana_parse
from zameen_crawl import fetch  # same cache, delay and Firecrawl fallback

ROOT = pathlib.Path(__file__).parent
CITY = sys.argv[1] if len(sys.argv) > 1 else "lahore"
OUT = ROOT / "out" / CITY
CITY_SLUG = {"lahore": "lahore-2", "islamabad": "islamabad-1", "rawalpindi": "rawalpindi-3", "karachi": "karachi-169"}[CITY]
SEARCH = {"buy": f"https://www.graana.com/sale/residential-properties-sale-{CITY_SLUG}/",
          "rent": f"https://www.graana.com/rent/residential-properties-rent-{CITY_SLUG}/"}


def crawl_listings():
    found, skipped = {}, []
    for purpose, base in SEARCH.items():
        page, total = 1, None
        while True:
            url = base if page == 1 else f"{base}?page={page}"
            ls, n = graana_parse.parse_search(fetch(url) or "")
            if ls is None:
                skipped.append(url)
            else:
                total = total or n
                for l in ls:
                    found[l["id"]] = l
            print(f"{purpose} page {page}: {len(found)} listings so far (of about {total})", flush=True)
            if not ls and page > 1 or total and page * 30 >= total or page > 400:
                break
            page += 1
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "graana_listings.json").write_text(json.dumps(list(found.values())))
    if skipped:
        print("pages skipped (security check or no data):", *skipped, sep="\n  ")
    return found


def crawl_areas(listings):
    ids = {int(l["area_id"]) for l in listings.values() if l.get("area_id")}
    lda_file = OUT / "lda_schemes.json"
    if lda_file.exists():  # approved schemes without listings: look their names up in Graana's area sitemaps
        from lahore_societies import clean_lda_name, key
        want = {key(clean_lda_name(s["scheme_name"])) for s in json.loads(lda_file.read_text())}
        for n in (1, 2, 3, 4, 5):
            xml = fetch(f"https://www.graana.com/sitemap-areas-{n}.xml") or ""
            for aid, slug in re.findall(r"https://www\.graana\.com/area/(\d+)/([^/<]+)/", xml):
                if key(slug.replace("_", " ").replace("-", " ")) in want:
                    ids.add(int(aid))
    areas = []
    for i, aid in enumerate(sorted(ids), 1):
        a = graana_parse.parse_area(fetch(f"https://www.graana.com/area/{aid}/x/") or "")
        if a:
            areas.append(a)
        if i % 50 == 0:
            print(f"area guides {i}/{len(ids)}", flush=True)
    (OUT / "graana_areas.json").write_text(json.dumps(areas))
    print("area guides read:", len(areas))


if __name__ == "__main__":
    crawl_areas(crawl_listings())
