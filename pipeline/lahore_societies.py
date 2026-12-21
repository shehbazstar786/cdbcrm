"""Every housing society in Lahore: LDA's approved-schemes list + Graana listings and area guides + OpenStreetMap names.

usage: python lahore_societies.py   -> out/lahore/societies.json (same shape as projects.json, read by build_city.py)

Inputs (all in out/lahore/):
  lda_schemes.json      LDA approved private housing schemes (lda.gop.pk/approved-schemes, the list embedded in the page)
  graana_listings.json  Graana sale and rent listings for Lahore (graana_parse.parse_search), no personal data
  graana_areas.json     Graana area guides (graana_parse.parse_area): coordinates of each area
  osm_names.json        named residential areas and neighbourhoods from OpenStreetMap (fallback coordinates)

A society gets coordinates from its Graana area guide first, then from an OpenStreetMap place with exactly the same
name. Names are matched only when they are the same after removing generic words ("housing", "scheme", "society",
"cooperative", "ltd"); a society we cannot place is counted as not located and never guessed onto the map.
"""
import hashlib
import json
import math
import pathlib
import re
import statistics
from collections import defaultdict

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "out" / "lahore"
BBOX = (31.15, 73.9, 31.8, 74.7)

GENERIC = {"housing", "scheme", "society", "cooperative", "co", "operative", "coopertaive", "cooprative", "cooperatve", "the", "of",
           "lahore", "ltd", "limited", "lsd", "chs", "hs", "pvt", "private", "and", "for", "project"}
ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10", "xi": "11", "xii": "12"}
SYN = {"gardens": "garden", "ph": "phase", "defence": "dha", "defense": "dha", "sec": "sector", "blk": "block"}


def key(name):
    n = (name or "").lower().replace("&", " and ").replace("-e-", " e ").replace("'", "")
    toks = [SYN.get(ROMAN.get(t, t), ROMAN.get(t, t)) for t in re.findall(r"[a-z]+|\d+", n)]
    return " ".join(t for t in toks if t not in GENERIC)


def in_lahore(lat, lng):
    return lat and lng and BBOX[0] < lat < BBOX[2] and BBOX[1] < lng < BBOX[3]


def clean_lda_name(n):
    n = re.sub(r"[“”\"]|â€œ|â€\x9d|â€", "", n or "")
    n = re.sub(r"\b(LSD|Ltd\.?|Limited)\b", "", n, flags=re.I)
    return re.sub(r"\s+", " ", n).strip(" ,.")


def title(n):
    small = {"e", "of", "and", "the"}
    return " ".join(w if (w.isupper() and len(w) <= 4) or w.lower() in small and i else w[:1].upper() + w[1:].lower()
                    for i, w in enumerate(n.split()))


def load(name, default):
    f = OUT / name
    return json.loads(f.read_text()) if f.exists() else default


def unit_label(home, beds, sizes):
    kind = {"villa": "house", "apartment": "flat", "portion": "portion"}.get(home, home)
    marla = statistics.median(sizes) / 225 if sizes else None
    size = (f" · {marla:.0f} marla" if marla >= 1.5 else f" · {statistics.median(sizes):,.0f} sq ft") if marla else ""
    return f"{beds} Bed {kind}{size}" if beds else f"{kind.title()}{size}"


def main():
    lda = load("lda_schemes.json", [])
    listings = load("graana_listings.json", [])
    areas = {int(a["id"]): a for a in load("graana_areas.json", []) if a.get("city") in (None, "Lahore")}
    osm = load("osm_names.json", {"areas": [], "places": []})
    osm_by_key = {}
    for p in osm["areas"] + osm["places"]:
        if p.get("name") and p.get("lat"):
            osm_by_key.setdefault(key(p["name"]), p)
    area_by_key = defaultdict(list)
    for a in areas.values():
        if in_lahore(a["lat"], a["lng"]):
            area_by_key[key(a["name"])].append(a)

    # 1. Graana areas that have listings
    # a sale under Rs 15 lakh or a monthly rent over Rs 20 lakh is a listing posted under the wrong purpose: leave it out
    misfiled = [l for l in listings if l.get("price") and (l["purpose"] == "buy" and l["price"] < 1.5e6 or l["purpose"] == "rent" and l["price"] > 2e6)]
    bad = {l["id"] for l in misfiled}
    by_area = defaultdict(list)
    for l in listings:
        if l.get("area_id") and l.get("price") and l["id"] not in bad:
            by_area[int(l["area_id"])].append(l)
    soc = {}
    for aid, ls in by_area.items():
        a = areas.get(aid)
        name = ls[0]["area"]
        lat, lng, where = (a["lat"], a["lng"], "Graana area guide") if a and in_lahore(a["lat"], a["lng"]) else (None, None, None)
        if not lat and key(name) in osm_by_key:
            o = osm_by_key[key(name)]
            lat, lng, where = o["lat"], o["lng"], "OpenStreetMap place with the same name"
        soc[f"g{aid}"] = {"mb_id": f"g{aid}", "graana_area_id": aid, "name": name, "lat": lat, "lng": lng, "located_by": where,
                          "listings": ls, "url": f"https://www.graana.com/area/{aid}/{re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')}/",
                          "description": (a or {}).get("description")}

    # 2. LDA approved schemes: join to the Graana area with the same name, else stand alone
    lda_joined = 0
    for s in lda:
        name = clean_lda_name(s.get("scheme_name"))
        k = key(name)
        fact = {"stage": s.get("approval_stage"), "date": s.get("date_of_approval"), "area": s.get("approved_area"),
                "residential_plots": s.get("residential_plots"), "commercial_plots": s.get("commercial_plots"),
                "blocks": s.get("approved_blocks") or None, "mauza": s.get("mauza"), "location": (s.get("location") or "").replace(" rn", "").strip(),
                "mortgage": s.get("mortgaged_plots_text"), "source": "https://lda.gop.pk/approved-schemes"}
        target = next((v for v in soc.values() if key(v["name"]) == k), None)
        if target:
            target.setdefault("lda", fact)
            target["lda_name"] = name
            lda_joined += 1
            continue
        lat = lng = where = None
        cand = area_by_key.get(k) or []
        if len(cand) == 1:
            lat, lng, where = cand[0]["lat"], cand[0]["lng"], "Graana area guide"
        elif k in osm_by_key:
            o = osm_by_key[k]
            lat, lng, where = o["lat"], o["lng"], "OpenStreetMap place with the same name"
        soc[f"l{s['id']}"] = {"mb_id": f"l{s['id']}", "name": title(name), "lat": lat, "lng": lng, "located_by": where, "listings": [],
                              "lda": fact, "url": "https://lda.gop.pk/approved-schemes",
                              "graana_area_id": cand[0]["id"] if len(cand) == 1 else None}

    # 3. blocks and sectors without their own coordinates: place them inside their parent area, flagged as approximate
    located_by_key = {key(v["name"]): v for v in soc.values() if v["lat"]}
    for v in soc.values():
        if v["lat"] or " - " not in v["name"]:
            continue
        parent = located_by_key.get(key(v["name"].split(" - ")[0]))
        if parent:
            h = int(hashlib.md5(v["name"].encode()).hexdigest()[:8], 16)
            ang, dist = (h % 360) * math.pi / 180, 0.0015 + (h >> 9) % 10 * 0.0002  # 170 to 370 m from the parent's point
            v["lat"], v["lng"] = parent["lat"] + dist * math.sin(ang), parent["lng"] + dist * math.cos(ang) / math.cos(math.radians(parent["lat"]))
            v["located_by"] = f"Approximate: inside {parent['name']}; the block's exact spot is not published"
            v["approximate"] = True

    out = []
    for v in soc.values():
        ls = v.pop("listings")
        sale = [l for l in ls if l["purpose"] == "buy"]
        rent = [l for l in ls if l["purpose"] == "rent"]
        homes = [l for l in ls if l["home"] in ("villa", "apartment", "portion")]
        units = defaultdict(list)
        for l in homes:
            if l.get("sqft"):
                units[(l["home"], l["beds"])].append(l["sqft"])
        configs = [{"bhk": b, "sqft": round(statistics.median(sz)), "kind": "apartment" if h == "apartment" else "villa", "type": h,
                    "title": unit_label(h, b, sz), "count": len(sz)} for (h, b), sz in sorted(units.items(), key=lambda x: (x[0][0], x[0][1] or 0))]
        kinds = sorted({"apartment" if l["home"] == "apartment" else "villa" for l in homes})
        lf = v.get("lda")
        out.append({
            **v,
            "kind": "society", "kinds": ["society"] + kinds,
            "locality": None, "developer": None, "status": None, "possession": None,
            "approval": f"LDA ({lf['stage']})" if lf and lf.get("stage") else None,
            "config_text": ", ".join(sorted({c["title"].split(" · ")[0] for c in configs})[:6]) or ("LDA approved scheme" if lf else None),
            "configs": {"units": configs, "by_bhk": {}},
            "sale_listings": [{"bhk": l["beds"], "price": l["price"], "sqft": l.get("sqft"),
                               "psf": round(l["price"] / l["sqft"]) if l.get("sqft") else None, "url": l["url"], "home": l["home"]}
                              for l in sale if l["home"] in ("villa", "apartment", "portion")],
            "rent_listings": [{"bhk": l["beds"], "price": l["price"], "sqft": l.get("sqft"), "url": l["url"], "home": l["home"],
                               "furnished": l.get("furnished")} for l in rent if l["home"] in ("villa", "apartment", "portion", "room")],
            "sale_count": len(sale), "rent_count": len(rent),
            "amenities": [], "images": [], "source": "graana" if v["mb_id"].startswith("g") else "lda",
        })
    located = [s for s in out if s["lat"]]
    print(f"societies {len(out)} · located {len(located)} · from listings {sum(1 for s in out if s['source'] == 'graana')}"
          f" · LDA schemes {len(lda)} (joined to a listed area {lda_joined}) · listings {len(listings)} ({len(misfiled)} filed under the wrong purpose, left out)")
    (OUT / "societies.json").write_text(json.dumps(out, indent=0))


if __name__ == "__main__":
    main()
