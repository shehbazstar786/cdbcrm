"""Merge Magicbricks projects, OSM shapes and verified research into the web data files.

usage: python build_city.py <city>  -> web/public/data/<city>.json, <city>-shapes.geojson, cities.json
"""
import json
import math
import pathlib
import re
import sys
from collections import defaultdict

import csv
import statistics
import urllib.parse

import geo
import pricing
import rooms_model
import verified

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "out"
WEB = ROOT.parent / "web" / "public" / "data"
GENERIC = {"the", "of", "at", "in", "sector", "lahore", "residency", "residences", "homes",
           "apartments", "apartment", "towers", "tower", "heights", "city", "phase", "park", "estate",
           "floors", "society", "cghs", "group", "housing", "and", "by", "new", "greens", "green", "plaza"}
TOWER_H = 55.0  # visual default height (m) for generated apartment towers; shapes are not data


def tokens(name):
    return {t for t in re.findall(r"[a-z0-9]+", (name or "").lower()) if t not in GENERIC and len(t) > 2}


UNIT_KIND = {"10002": "apartment", "10021": "apartment", "10003": "builder floor", "10000": "plot", "10017": "villa",
             "10007": "commercial", "10008": "commercial", "10009": "commercial", "10022": "apartment"}


def kind_of(p):
    if p.get("kind"):  # portals that give a type per project (Zameen) set it directly
        return p["kind"]
    t = (p.get("config_text") or "").lower()
    if not t:
        codes = [u["kind"] for u in (p.get("configs") or {}).get("units", []) or p.get("card_units") or []] + (p.get("type_codes") or [])
        kinds = [UNIT_KIND.get(c, "other") for c in codes]
        if kinds:
            for k in ("apartment", "builder floor", "villa", "plot", "commercial"):
                if k in kinds:
                    return k
        return infer_kind_from_name(p)
    if "apartment" in t or "penthouse" in t or "studio" in t or "flat" in t:
        return "apartment"
    if "floor" in t:
        return "builder floor"
    if "villa" in t or "house" in t:
        return "villa"
    if "plot" in t or "land" in t:
        return "plot"
    return "apartment" if re.search(r"\bbhk\b", t) else "other"


def infer_kind_from_name(p):
    """Last resort when the portal gives no type. Marked as inferred on the card."""
    n = " " + (p.get("name") or "").lower() + " "
    if re.search(r"\b(plots?|land)\b", n):
        return "plot~"
    if re.search(r"\b(villas?|kothi|bungalows?)\b", n):
        return "villa~"
    if re.search(r"\bfloors?\b", n):
        return "builder floor~"
    if re.search(r"\b(business|centre|center|mall|plaza|office|offices|commercial|corporate|hotel|hub|arcade|market|retail|square|district|spaces?)\b", n) and not p.get("units"):
        return "commercial~"
    if re.search(r"\b(business|corporate|mall|office|commercial|district)\b", n):
        return "commercial~"
    return "apartment~"


class Grid:
    """Bucket features by 0.01 degree cells for fast nearby lookups."""

    def __init__(self, items, key):
        self.cells = defaultdict(list)
        for it in items:
            x, y = key(it)
            self.cells[(int(x * 100), int(y * 100))].append(it)

    def near(self, pt, r=1):
        cx, cy = int(pt[0] * 100), int(pt[1] * 100)
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                yield from self.cells.get((cx + dx, cy + dy), [])


def match_area(project, area_grid):
    """OSM named area that contains the project point, or a name-matching one within 300 m."""
    pt = (project["lng"], project["lat"])
    pt_tokens = tokens(project["name"])
    best, best_score = None, 0
    for a in area_grid.near(pt):
        ring = a["geometry"]["coordinates"][0]
        inside = geo.point_in_ring(pt, ring)
        shared = len(pt_tokens & tokens(a["properties"]["name"]))
        if not inside and not shared:
            continue
        d = 0 if inside else geo.dist_m(pt, geo.centroid(ring))
        if d > 300:
            continue
        # skip neighbourhood-sized areas (whole sectors, DLF phases) unless the project itself is that big
        size = geo.area_m2(ring)
        limit = max(250_000, 3 * (project.get("acres") or 0) * 4047)
        if size > limit:
            continue
        score = shared * 10 + (5 if inside else 0) - d / 100
        if score > best_score:
            best, best_score = a, score
    return best


def dedupe(projects):
    """Merge listings with the same name tokens less than 400 m apart (phases, duplicates)."""
    kept = []
    for p in projects:
        for q in kept:
            if p.get("source") == q.get("source") and tokens(p["name"]) == tokens(q["name"]) and tokens(p["name"]) and \
                    geo.dist_m((p["lng"], p["lat"]), (q["lng"], q["lat"])) < 400:
                q.setdefault("merged", []).append(p["url"])
                break
        else:
            kept.append(p)
    return kept


def portal_units(p, unit_word="BHK"):
    if p.get("zameen_id"):
        return zameen_units(p)
    if p.get("kind") == "society":
        return [{"label": f"{u['title']} ({u['count']} listing{'s' if u['count'] > 1 else ''})", "bhk": u["bhk"], "size_sqft": u["sqft"],
                 "kind": u["kind"], "bedrooms": [], "rooms_complete": False, "confidence": "portal", "source": p["url"], "page": None}
                for u in (p.get("configs") or {}).get("units", [])]
    units = []
    for u in (p.get("configs") or {}).get("units", []) or p.get("card_units") or []:
        units.append({"label": f"{u['bhk']} BHK {int(u['sqft']):,} sq ft" if u["bhk"] else f"{int(u['sqft']):,} sq ft",
                      "bhk": u["bhk"], "size_sqft": u["sqft"], "bedrooms": [], "rooms_complete": False,
                      "confidence": "portal", "source": p["url"], "page": None})
    return units


def zameen_units(p):
    """Zameen offerings -> unit types. Developer list prices stay on the unit; sizes keep the printed unit (marla, sq ft)."""
    units = []
    for u in (p.get("configs") or {}).get("units", []):
        if u["kind"] not in ("apartment", "villa", "builder floor", "plot"):
            continue
        label = u["title"] or u["type"]
        if u.get("size_text") and u["size_text"] not in label and "sq ft" not in u["size_text"]:
            label += f" · {u['size_text']}"
        units.append({"label": label, "bhk": u["bhk"], "size_sqft": u["sqft"], "size_max_sqft": u.get("sqft_max"), "kind": u["kind"],
                      "price_min": u.get("price_min"), "price_max": u.get("price_max"),
                      "bedrooms": [], "rooms_complete": False, "confidence": "portal", "source": p["url"], "page": None})
    return units


def norm(name):
    return " ".join(re.findall(r"[a-z0-9]+", (name or "").lower()))


def match_verified(v, projects, taken=()):
    """Portal project for a verified society: a match name must appear whole in the portal name, same sector if known."""
    best = None
    for p in projects:
        if p["mb_id"] in taken:
            continue
        if v.get("sector") and not re.search(rf"\b{v['sector']}\b", p.get("locality") or ""):
            continue
        n = f" {norm(p['name'])} "
        if any(f" {norm(m)} " in n for m in v["match"]):
            if best is None or len(p["name"]) < len(best["name"]):
                best = p
    return best


def events_for(s, city_name="Lahore"):
    ev = []
    sid = s["id"]
    src = s.get("url")
    ev.append({"sid": sid, "step": "Located on map", "finding": f"{s['locality'] or city_name} · {s['lat']:.4f}, {s['lng']:.4f}", "url": src})
    bits = [f"{int(s['towers'])} towers" if s.get("towers") else None, f"{int(s['units']):,} units" if s.get("units") else None,
            f"{s['acres']} acres" if s.get("acres") else None]
    if any(bits):
        ev.append({"sid": sid, "step": "Project page read", "finding": " · ".join(b for b in bits if b), "url": src})
    if s.get("rera_id"):
        ev.append({"sid": sid, "step": "RERA registration", "finding": s["rera_id"][:60], "url": src})
    if s.get("located_by"):
        ev.append({"sid": sid, "step": "Placed on the map", "finding": s["located_by"], "url": src})
    if s.get("lda"):
        f = s["lda"]
        bits = [f.get("stage"), f"approved {f['date']}" if f.get("date") else None,
                f"{f['residential_plots']:,} residential plots" if isinstance(f.get("residential_plots"), int) and f["residential_plots"] else None]
        ev.append({"sid": sid, "step": "LDA approved schemes list", "finding": " · ".join(b for b in bits if b), "url": f["source"], "verified": True})
    if s.get("source") == "graana" and (s.get("sale_count") or s.get("rent_count")):
        ev.append({"sid": sid, "step": "Live listings read", "finding": f"{s.get('rent_count') or 0} for rent · {s.get('sale_count') or 0} for sale on Graana", "url": src})
    if s.get("approval") and not s.get("lda"):
        ev.append({"sid": sid, "step": "Approval listed", "finding": f"{s['approval']} approved (as listed on the portal)", "url": src})
    dev = [(b, v) for b, v in (s.get("dev_prices") or {}).items()]
    if dev:
        ev.append({"sid": sid, "step": "Developer prices read", "finding": " · ".join(f"{b} Bed from {pricing.money(v['min'], s.get('_cur'))}" for b, v in dev[:4]), "url": src})
    if s["amenities"]:
        ev.append({"sid": sid, "step": f"{len(s['amenities'])} amenities listed", "finding": ", ".join(s["amenities"][:4]), "url": src})
    for k, f in s.get("amen_facts", {}).items():
        ev.append({"sid": sid, "step": f"Checked {k} court", "finding": f"{f['value']} · p.{f.get('page')}", "url": f["source"], "verified": True})
    for u in s["unit_types"]:
        if u.get("ai"):
            a = u["ai"]
            bits = [f"narrowest bedroom {a['min_short']:.2f} ft" if a.get("min_short") else None,
                    f"every bedroom at least {a['long_lb']} ft long" if a.get("long_lb") else None,
                    f"and at least {a['area_lb']} sq ft" if a.get("area_lb") else None]
            ev.append({"sid": sid, "step": "Jev read floor plan", "finding": f"{u['bhk']} BHK · " + ", ".join(b for b in bits if b),
                       "url": u["source"], "verified": True, "unit": u["label"]})
            continue
        if u["bedrooms"] and u.get("confidence") == "ocr":
            rooms = ", ".join(f"{a:.1f} x {b:.1f} ft" for a, b in u["bedrooms"])
            ev.append({"sid": sid, "step": f"Read floor plan ({u.get('checked_by')})", "finding": f"{u['bhk']} BHK · bedrooms {rooms}",
                       "url": u["source"], "verified": True, "unit": u["label"]})
            continue
        if u["bedrooms"]:
            printed = ", ".join(u.get("bedrooms_printed") or [])
            ev.append({"sid": sid, "step": f"Reading plan p.{u['page']}", "finding": f"{u['label']} · bedrooms {printed}",
                       "url": u["source"], "verified": u["confidence"] == "primary", "unit": u["label"]})
        elif u.get("size_sqft"):
            ev.append({"sid": sid, "step": "Unit type listed", "finding": u["label"], "url": u["source"]})
    return ev


def shapes_for(s, area, bld_grid, sid_seed):
    feats = []
    is_tall = s["kind"] == "apartment"
    if area:
        ring = area["geometry"]["coordinates"][0]
        feats.append({"type": "Feature", "properties": {"sid": s["id"], "role": "site"}, "geometry": {"type": "Polygon", "coordinates": [ring]}})
        x0, y0, x1, y1 = geo.bbox(ring)
        inside = [b for b in bld_grid.near(geo.centroid(ring), r=2)
                  if x0 <= b["_c"][0] <= x1 and y0 <= b["_c"][1] <= y1 and geo.point_in_ring(b["_c"], ring)]
        if inside:
            for b in inside:
                h = b["properties"]["h"] or (TOWER_H if is_tall else 9.0)
                feats.append({"type": "Feature", "properties": {"sid": s["id"], "role": "bld", "h": h, "shape": "osm"}, "geometry": b["geometry"]})
            return feats, "osm"
        site, shape = ring, "osm-site"
    else:
        r = math.sqrt((s.get("acres") or 3) * 4047 / math.pi) if (s.get("acres") or 0) < 200 else 120
        if s["kind"] == "society":
            r = 170  # a society is a neighbourhood; its true boundary is not known, so a fixed visual circle
        site, shape = geo.circle((s["lng"], s["lat"]), max(40, min(r, 400))), "generated"
        feats.append({"type": "Feature", "properties": {"sid": s["id"], "role": "site"}, "geometry": {"type": "Polygon", "coordinates": [site]}})
    if s["kind"] == "plot":
        return feats, shape
    if s["kind"] == "society":
        n = 9
    else:
        n = None
    n = n or int(s.get("towers") or 0) or ((1 if s.get("kinds") is not None else max(2, min(12, round((s.get("units") or 300) / 120)))) if is_tall else 8)
    w, d = (24, 18) if is_tall else (12, 10)
    for t in geo.generate_towers(site, n, seed=sid_seed, w_m=w, d_m=d):
        feats.append({"type": "Feature", "properties": {"sid": s["id"], "role": "bld", "h": TOWER_H if is_tall else 10.0, "shape": "generated"},
                      "geometry": {"type": "Polygon", "coordinates": [t]}})
    return feats, shape


def main(city="lahore"):
    cfg = json.loads((ROOT.parent / "data" / "cities.json").read_text())[city]
    out = OUT / city
    source = cfg.get("source", "magicbricks")
    loc = cfg.get("locale") or {}
    cur = loc.get("currency", "₹")
    pricing.CUR = cur
    pricing.UNIT = loc.get("unit", "BHK")
    pricing.USUAL_YIELD = loc.get("usual_yield", "2 to 4%")
    raw = json.loads((out / ("projects.json" if source == "zameen" else "mb_projects.json")).read_text())
    for p in raw:
        p.setdefault("source", "zameen" if source == "zameen" else "magicbricks")
    if (out / "societies.json").exists():  # every society (LDA list + Graana listings), see lahore_societies.py
        raw += json.loads((out / "societies.json").read_text())
    s_, w_, n_, e_ = cfg["bbox"]
    pad = 0.15  # projects just outside the configured box (new schemes on the city edge) still count
    located = [p for p in raw if p.get("lat") and p.get("lng") and s_ - pad < p["lat"] < n_ + pad and w_ - pad < p["lng"] < e_ + pad
               and (not p.get("city") or p["city"].lower() == cfg["name"].lower())]
    not_located = len(raw) - len(located)
    projects = dedupe(located)
    areas_file = out / "osm_areas.geojson"
    areas = json.loads(areas_file.read_text())["features"] if areas_file.exists() else []
    area_grid = Grid(areas, lambda a: geo.centroid(a["geometry"]["coordinates"][0]))
    blds_file = out / "osm_buildings.geojson"
    blds = json.loads(blds_file.read_text())["features"] if blds_file.exists() else []
    for b in blds:
        b["_c"] = geo.centroid(b["geometry"]["coordinates"][0])
    bld_grid = Grid(blds, lambda b: b["_c"])

    vfile = verified.ROOT / "data" / "verified" / f"{city}.json"
    ver = verified.load_verified(vfile) if vfile.exists() else []
    societies, shapes, events, used_areas = [], [], [], set()
    for i, p in enumerate(projects):
        s = {"id": f"s{p['mb_id']}", "name": p["name"], "developer": p.get("developer"), "locality": p.get("locality"),
             "lat": round(p["lat"], 6), "lng": round(p["lng"], 6), "status": p.get("status"), "possession": p.get("possession"),
             "rera_id": p.get("rera_id"), "units": p.get("units"), "towers": p.get("towers"), "acres": p.get("acres"),
             "price_min": p.get("price_min"), "price_max": p.get("price_max"), "kind": kind_of(p).rstrip("~"),
             "kind_inferred": kind_of(p).endswith("~"),
             "config_text": p.get("config_text"), "amenities": p.get("amenities") or [], "amen_facts": {},
             "unit_types": portal_units(p), "url": p["url"], "brochure_url": p.get("brochure_url"),
             "plan_links": {b: v["plan_images"] for b, v in ((p.get("configs") or {}).get("by_bhk") or {}).items() if v.get("plan_images")},
             "approval": p.get("approval"), "kinds": p.get("kinds"), "marketed_by": p.get("marketed_by"),
             "source": p.get("source"), "lda": p.get("lda"), "located_by": p.get("located_by"), "approximate": p.get("approximate"), "graana_area_id": p.get("graana_area_id"),
             "floor_plans": {k: v[:2] for k, v in list((p.get("plans") or {}).items())[:12]},
             "videos": p.get("videos") or [], "walkthrough_3d": p.get("walkthrough_3d") or [], "approachability": p.get("approachability"),
             "verified": False, "note": None, "images": p.get("images") or [],
             "rating": p.get("rating"), "rating_count": p.get("rating_count"), "review_count": p.get("review_count"),
             "ratings": p.get("ratings") or {}, "reviews": p.get("reviews") or [], "locality_rating": p.get("locality_rating"),
             "sale_count": p.get("sale_count"), "rent_count": p.get("rent_count"), "psf_now": p.get("psf_now"),
             "trend": p.get("trend") or [], "description": p.get("description"),
             "gmaps": "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(f"{p['name']}, {p.get('locality') or ''}, {cfg['name']}"),
             "prices": pricing.listing_stats(p), "_cur": cur}
        # developer list prices per bedroom count (Zameen): shown as "developer price", never as a listing median
        dev = {b: {"min": v["price_min"], "max": v["price_max"], "n": v["n"]} for b, v in ((p.get("configs") or {}).get("by_bhk") or {}).items()
               if source == "zameen" and v.get("price_min")}
        if dev:
            s["dev_prices"] = {int(b): v for b, v in sorted(dev.items(), key=lambda x: int(x[0]))}
            for b, v in s["dev_prices"].items():
                s["prices"].setdefault(b, {})["dev"] = v
        if s["towers"] and s["towers"] > 60:  # portal typo (e.g. 1500 towers): not plausible, drop it
            s["towers"] = None
        p["_s"] = s
        societies.append(s)

    taken = set()
    for v in ver:
        p = match_verified(v, projects, taken)
        if not p:
            print("verified society not found in portal data:", v["name"])
            continue
        taken.add(p["mb_id"])
        s = p["_s"]
        s["verified"] = bool(v["unit_types"])
        s["note"] = v["note"]
        s["amen_facts"] = v["amen_facts"]
        if v["unit_types"]:
            s["unit_types"] = v["unit_types"] + [u for u in s["unit_types"] if u["bhk"] not in {x["bhk"] for x in v["unit_types"]}]

    # bedroom sizes read from floor plan images: local OCR first (every printed size), Jev as a fallback and cross-check
    vdir = verified.ROOT / "data" / "verified"
    ai_plans = json.loads((vdir / f"{city}-ai.json").read_text())["plans"] if (vdir / f"{city}-ai.json").exists() else {}
    ocr_plans = json.loads((vdir / f"{city}-ocr.json").read_text())["plans"] if (vdir / f"{city}-ocr.json").exists() else {}
    by_sid = {s["id"]: s for s in societies}
    for url in set(ai_plans) | set(ocr_plans):
        o, j = ocr_plans.get(url, {}), ai_plans.get(url, {})
        s = by_sid.get(o.get("sid") or j.get("sid"))
        if not s or s.get("verified"):
            continue
        bhk = j.get("bhk") or o.get("bhk_listed") or j.get("bhk_listed")
        sizes = [u.get("size_sqft") or u.get("super_sqft") for u in s["unit_types"] if u.get("bhk") == bhk and (u.get("size_sqft") or u.get("super_sqft"))]
        unit = {"label": f"{bhk} BHK floor plan", "bhk": bhk, "size_range": [min(sizes), max(sizes)] if sizes else None,
                "source": url, "page": "plan image"}
        beds = [b["ft"] for b in o.get("bedrooms") or []]
        if o.get("status") == "read":
            unit.update(bedrooms=[list(b) for b in beds], rooms_complete=True, confidence="ocr", checked_by=o.get("checked_by"))
        elif beds and o.get("status") != "OCR and Jev disagree":
            unit.update(bedrooms=[list(b) for b in beds], rooms_complete=False, confidence="ocr", checked_by="OCR, some bedrooms")
        elif j.get("status") == "read" and o.get("status") != "OCR and Jev disagree":
            ai = {k: j.get(k) for k in ("min_short", "long_lb", "long_ub", "area_lb", "area_ub")}
            if ai.get("area_lb"):
                ai["area_lb"] -= 2  # spot checks found a 119.9 sq ft room passed as "at least 120": keep a small margin
            unit.update(bedrooms=[], rooms_complete=False, ai=ai, confidence="ai", checked_by="Jev only")
        else:
            continue
        s["unit_types"].append(unit)
        s["ai_read"] = True

    # bedroom sizes OCR'd from builder brochure pages. A page can hold two unit plans side by side, so a
    # brochure reading is never "complete": a failing room still fails, passing rooms only make it "likely".
    br_file = vdir / f"{city}-brochures.json"
    brochures = json.loads(br_file.read_text())["brochures"] if br_file.exists() else {}
    for sid, b in brochures.items():
        s = by_sid.get(sid)
        if not s or s.get("verified") or b.get("status") != "read":
            continue
        seen = set()
        for pg in b["pages"]:
            beds = sorted(tuple(x["ft"]) for x in pg["bedrooms"])
            if not beds or tuple(beds) in seen:
                continue
            seen.add(tuple(beds))
            s["unit_types"].append({"label": f"{pg['bhk']} BHK plan" if pg.get("bhk") else "Unit plan", "bhk": pg.get("bhk"),
                                    "bedrooms": [list(x) for x in beds], "rooms_complete": False, "confidence": "ocr",
                                    "checked_by": "OCR of the brochure", "source": b["url"], "page": str(pg["page"])})
            s["ai_read"] = True

    # bedroom sizes OCR'd from HRERA filings (approved building plans, floor plan drawings); same caution as brochures
    hr_file = vdir / f"{city}-hrera.json"
    hrera = json.loads(hr_file.read_text())["societies"] if hr_file.exists() else {}
    for sid, h in hrera.items():
        s = by_sid.get(sid)
        if not s or s.get("verified"):
            continue
        seen = set()
        for doc in h.get("read", []):
            for pg in doc.get("pages", []):
                beds = sorted(tuple(x["ft"]) for x in pg["bedrooms"])
                if not beds or tuple(beds) in seen:
                    continue
                seen.add(tuple(beds))
                s["unit_types"].append({"label": f"{pg['bhk']} BHK plan" if pg.get("bhk") else "Unit plan", "bhk": pg.get("bhk"),
                                        "bedrooms": [list(x) for x in beds], "rooms_complete": False, "confidence": "ocr",
                                        "checked_by": f"OCR of HRERA filing: {doc['doc'].title()[:60]}", "source": h["project"], "page": str(pg["page"])})
                s["ai_read"] = True

    # floor plans found on other sites by the plan finder, then OCR'd (found_ocr.py)
    fd_file = vdir / f"{city}-found.json"
    found = json.loads(fd_file.read_text())["societies"] if fd_file.exists() else {}
    for sid, reads in found.items():
        s = by_sid.get(sid)
        if not s or s.get("verified"):
            continue
        for r in reads:
            pages = r.get("pages") or ([{"page": None, "bhk": r.get("bhk"), "bedrooms": r.get("bedrooms") or []}] if r.get("bedrooms") else [])
            for pg in pages:
                beds = sorted(tuple(x["ft"]) for x in pg["bedrooms"])
                if not beds:
                    continue
                s["unit_types"].append({"label": f"{pg['bhk']} BHK plan" if pg.get("bhk") else "Unit plan", "bhk": pg.get("bhk"),
                                        "bedrooms": [list(x) for x in beds], "rooms_complete": r.get("status") == "read" and r["kind"] == "image",
                                        "confidence": "ocr", "checked_by": "OCR of a plan found online", "source": r.get("found_on") or r["url"],
                                        "page": str(pg["page"]) if pg.get("page") else "plan image"})
                s["ai_read"] = True

    # smallest-bedroom lower bounds from unit size, for units whose plans are unread
    room_model = rooms_model.fit(ver)
    for s in societies:
        for u in s["unit_types"]:
            if not u.get("bedrooms"):
                lb = rooms_model.lower_bounds(room_model, u.get("super_sqft") or u.get("size_sqft"), u.get("bhk"))
                if lb:
                    u["est_short"], u["est_area"] = lb

    # nearby places from OpenStreetMap
    pois_file = out / "osm_pois.json"
    pois = json.loads(pois_file.read_text()) if pois_file.exists() else []
    poi_grid = Grid(pois, lambda q: (q["lng"], q["lat"]))
    for s in societies:
        here = (s["lng"], s["lat"])
        near = {}
        for q in poi_grid.near(here, r=3):
            d = geo.dist_m(here, (q["lng"], q["lat"]))
            if d > 3000:
                continue
            k = q["k"]
            if k not in near or d < near[k]["m"]:
                near[k] = {"m": round(d, -1), "name": q["name"], "n": near.get(k, {}).get("n", 0)}
            if d <= 1000:
                near[k]["n"] = near[k].get("n", 0) + 1
        s["nearby"] = near

    # Flat Finder score (0-10): residents' rating, what is nearby, amenities. Shown with its parts.
    for s in societies:
        parts = {}
        if s.get("rating"):
            parts["residents"] = round(s["rating"] * 2, 1)
        nb = s["nearby"]
        reach = [nb.get("park", {}).get("m", 9e9) <= 500, nb.get("metro", {}).get("m", 9e9) <= 1500 or nb.get("rail", {}).get("m", 9e9) <= 1500,
                 nb.get("school", {}).get("m", 9e9) <= 1000, nb.get("hospital", {}).get("m", 9e9) <= 2000, nb.get("shopping", {}).get("m", 9e9) <= 1500]
        parts["nearby"] = round(10 * sum(reach) / len(reach), 1)
        if s["amenities"] or s["kind"] != "society":
            parts["amenities"] = round(min(10, len(s["amenities"]) / 3), 1)
        w = {"residents": 0.5, "nearby": 0.3, "amenities": 0.2}
        tot = sum(w[k] for k in parts)
        s["score"] = round(sum(parts[k] * w[k] for k in parts) / tot, 1)
        s["score_parts"] = parts

    # prices: real listing medians first, then labelled estimates
    model = pricing.fit_yields(societies)
    if not model["pairs"]:
        model["city_yield"] = None  # no society has both a sale and a rent median: no rent estimates for this city
    print("price cells flagged as likely typos:", pricing.flag_outliers(societies))
    loc_psf = defaultdict(list)
    for s in societies:
        for b in s["prices"].values():
            if b.get("psf") and "buy" not in b.get("flags", {}):
                loc_psf[s["locality"]].append(b["psf"])
    for s in societies:
        sizes = defaultdict(list)
        for u in s["unit_types"]:
            size = u.get("super_sqft") or u.get("size_sqft")
            if u.get("bhk") and size:
                sizes[u["bhk"]].append(size)
        own = [b["psf"] for b in s["prices"].values() if b.get("psf") and "buy" not in b.get("flags", {})]
        psf = statistics.median(own) if own else s.get("psf_now") or (statistics.median(loc_psf[s["locality"]]) if len(loc_psf[s["locality"]]) >= 3 else None)
        if s["kind"] in ("apartment", "builder floor", "villa", "society") and model["city_yield"]:
            pricing.add_estimates(s, model, {b: statistics.median(v) for b, v in sizes.items()}, psf)
        s["prices"] = {str(b): v for b, v in sorted(s["prices"].items())}

    for i, s in enumerate(societies):
        area = match_area(s, area_grid)
        if area and area["properties"]["osm"] in used_areas:
            area = None  # another society already owns this boundary
        if area:
            used_areas.add(area["properties"]["osm"])
            s["osm_area"] = area["properties"]["osm"]
        f, shape = shapes_for(s, area, bld_grid, i)
        s["shape"] = shape
        shapes.extend(f)
        events.extend(events_for(s, cfg["name"]))

    WEB.mkdir(parents=True, exist_ok=True)
    for s in societies:
        s.pop("_cur", None)
    doc = {"city": {"id": city, "name": cfg["name"], "center": cfg["center"], "zoom": cfg["zoom"], "source": source, "locale": loc},
            "price_model": model,
            "room_model": room_model,
            "counts": {"listed": len(raw), "on_map": len(societies), "not_located": not_located,
                       "ai_read": sum(1 for s in societies if s.get("ai_read")),
                       "for_sale": sum(s["sale_count"] or 0 for s in societies), "for_rent": sum(s["rent_count"] or 0 for s in societies),
                       "verified": sum(s["verified"] for s in societies)},
            "sources": cfg.get("sources") or (["Graana.com listings and area guides", "LDA approved private housing schemes", "Zameen.com new-project pages", "OpenStreetMap contributors"] if source == "zameen" else
                                              ["Magicbricks project pages", "OpenStreetMap contributors", "HRERA Gurugram", "Builder brochures (verified rows)"]),
            "societies": societies, "events": events}
    details = {}
    for s in societies:  # heavy per-society text, loaded only when a card opens
        details[s["id"]] = {k: s.pop(k) for k in ("reviews", "description", "trend", "ratings", "images")}
    (WEB / f"{city}.json").write_text(json.dumps(doc, separators=(",", ":")))
    (WEB / f"{city}-details.json").write_text(json.dumps(details, separators=(",", ":")))
    for s in societies:
        s.update(details[s["id"]])
    write_csv(WEB / f"{city}-societies.csv", WEB / f"{city}-units.csv", societies, (loc.get("portal") or "magicbricks").lower(), loc.get("unit", "BHK"))
    for f in shapes:
        f["geometry"]["coordinates"] = [[[round(x, 5), round(y, 5)] for x, y in r] for r in f["geometry"]["coordinates"]]
        if "h" in f["properties"]:
            f["properties"]["h"] = round(f["properties"]["h"])
    (WEB / f"{city}-shapes.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": shapes}, separators=(",", ":")))
    from collections import Counter
    built = sorted(p.stem for p in WEB.glob("*.json") if p.stem != "cities")
    all_cfg = json.loads((ROOT.parent / "data" / "cities.json").read_text())
    (WEB / "cities.json").write_text(json.dumps({c: {"name": all_cfg[c]["name"]} for c in built if c in all_cfg}, ensure_ascii=False))
    print(doc["counts"], Counter(s["shape"] for s in societies), Counter(s["kind"] for s in societies), "features", len(shapes))


def write_csv(soc_path, unit_path, societies, portal="magicbricks", unit="BHK"):
    """Flat exports: one row per society, and one row per unit type with bedroom sizes."""
    cols = ["id", "name", "developer", "locality", "type", "lat", "lng", "status", "possession", "rera_id", "towers", "units", "acres",
            "listings_for_sale", "listings_for_rent", "price_range_min", "price_range_max", "price_per_sqft"]
    u = unit.lower()
    for b in range(1, 6):
        cols += [f"buy_{b}{u}_median", f"buy_{b}{u}_estimate", f"rent_{b}{u}_median", f"rent_{b}{u}_estimate", f"{b}{u}_price_flag"]
        if portal != "magicbricks":
            cols += [f"developer_price_{b}{u}_min", f"developer_price_{b}{u}_max"]
    cols += ["rating", "rating_count", "review_count", "amenities", "verified", "smallest_bedroom_ft", f"{portal}_url", "google_maps_url"]
    with open(soc_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for s in societies:
            rooms = [r for u in s["unit_types"] for r in (u.get("bedrooms") or [])]
            smallest = min(rooms, key=lambda r: r[0]) if rooms else None
            row = [s["id"], s["name"], s["developer"], s["locality"], s["kind"], s["lat"], s["lng"], s["status"], s["possession"], s["rera_id"],
                   s["towers"], s["units"], s["acres"], s["sale_count"], s["rent_count"], s["price_min"], s["price_max"], s["psf_now"]]
            for b in range(1, 6):
                p = s["prices"].get(str(b), {})
                row += [(p.get("buy") or {}).get("median"), (p.get("buy_est") or {}).get("value"),
                        (p.get("rent") or {}).get("median"), (p.get("rent_est") or {}).get("value"),
                        "; ".join(f"{k}: {v}" for k, v in (p.get("flags") or {}).items()) or None]
                if portal != "magicbricks":
                    row += [(p.get("dev") or {}).get("min"), (p.get("dev") or {}).get("max")]
            row += [s["rating"], s["rating_count"], s["review_count"], "; ".join(s["amenities"]), s["verified"],
                    f"{smallest[0]:.2f} x {smallest[1]:.2f}" if smallest else None, s["url"], s["gmaps"]]
            w.writerow(row)
    with open(unit_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["society_id", "society", "unit", "bhk", "super_sqft", "carpet_sqft", "listed_sqft", "bedrooms_ft", "all_bedrooms_read",
                    "ai_narrowest_bedroom_ft", "ai_every_bedroom_long_side_at_least_ft", "ai_every_bedroom_area_at_least_sqft", "confidence", "source", "page"])
        for s in societies:
            for u in s["unit_types"]:
                w.writerow([s["id"], s["name"], u["label"], u.get("bhk"), u.get("super_sqft"), u.get("carpet_sqft"), u.get("size_sqft"),
                            "; ".join(f"{a:.2f} x {b:.2f}" for a, b in u.get("bedrooms") or []), u.get("rooms_complete"),
                            (u.get("ai") or {}).get("min_short"), (u.get("ai") or {}).get("long_lb"), (u.get("ai") or {}).get("area_lb"),
                            u.get("confidence"), u.get("source"), u.get("page")])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "lahore")
