"""Parse Zameen.com (Pakistan) new-project pages into the same project shape the Magicbricks parser produces.

A Zameen project page is a Next.js page: everything we need sits in <script id="__NEXT_DATA__"> under
props.pageProps.initialState.contentApi.queries['getProjectDetail("<slug>")'].data.

Sizes: Zameen lists unit sizes in square feet, marla, kanal or square yards. We convert to square feet with the
Lahore (LDA / Zameen) convention 1 marla = 225 sq ft, 1 kanal = 20 marla = 4,500 sq ft, and keep the size as
printed in the unit label so nothing is hidden by the conversion.
"""
import html as _html
import json
import re

SQFT_PER = {"square_feet": 1.0, "sqft": 1.0, "marla": 225.0, "kanal": 4500.0, "square_yards": 9.0, "sqyd": 9.0,
            "square_meters": 10.7639, "sqm": 10.7639, "acre": 43560.0}
UNIT_LABEL = {"square_feet": "sq ft", "marla": "marla", "kanal": "kanal", "square_yards": "sq yd", "square_meters": "sq m", "acre": "acre"}

# Zameen property type -> Ghar Map kind ("villa" is a house)
TYPE_KIND = {
    "flats": "apartment", "flat": "apartment", "penthouse": "apartment", "apartments": "apartment", "studio": "apartment",
    "houses": "villa", "house": "villa", "townhouses": "villa", "townhouse": "villa", "villas": "villa", "farm houses": "villa",
    "farm house": "villa", "upper portion": "builder floor", "lower portion": "builder floor",
    "plots": "plot", "residential plots": "plot", "plot file": "plot", "farmhouse plots": "plot", "plot": "plot",
    "commercial": "commercial", "shops": "commercial", "shop": "commercial", "offices": "commercial", "office": "commercial",
    "buildings": "commercial", "commercial plots": "commercial", "hotel suites": "commercial", "warehouse": "commercial",
}
KIND_ORDER = ["apartment", "villa", "builder floor", "plot", "commercial"]
SKIP_FEATURE_VALUES = {"", "0", "no", "none", "false", "n/a"}


def next_data(page_html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page_html or "", re.S)
    return json.loads(m.group(1)) if m else None


def project_data(page_html):
    d = next_data(page_html)
    if not d:
        return None
    queries = (((d.get("props") or {}).get("pageProps") or {}).get("initialState") or {}).get("contentApi", {}).get("queries") or {}
    for k, v in queries.items():
        if k.startswith("getProjectDetail") and isinstance(v, dict) and v.get("data"):
            return v["data"]
    return None


def _num(v):
    try:
        f = float(v)
        return f if f == f and f > 0 else None
    except (TypeError, ValueError):
        return None


def to_sqft(value, unit):
    v = _num(value)
    u = (unit or "square_feet").lower()
    return round(v * SQFT_PER[u], 1) if v and u in SQFT_PER else None


def _size_label(value, unit):
    v = _num(value)
    if not v:
        return ""
    u = (unit or "square_feet").lower()
    lab = UNIT_LABEL.get(u, u.replace("_", " "))
    s = f"{v:,.0f}" if v >= 100 or v == int(v) else f"{v:g}"
    return f"{s} {lab}"


def kind_for_type(title):
    return TYPE_KIND.get((title or "").strip().lower(), "other")


def _text(raw, n=900):
    t = re.sub(r"<[^>]+>", " ", raw or "")
    t = re.sub(r"\s+", " ", _html.unescape(t)).strip()
    return t[:n].rsplit(" ", 1)[0] + "…" if len(t) > n else t


def _bedrooms(offering):
    for f in offering.get("offering_features") or []:
        if (f.get("offering_features") or f.get("title") or "").lower().startswith("bedroom"):
            try:
                return int(str(f.get("value")).strip())
            except ValueError:
                return None
    m = re.search(r"(\d+)\s*bed", offering.get("title") or "", re.I)
    if m:
        return int(m.group(1))
    return None


def _cdn_thumb(url):
    """content-cdn.zameen.com/<name> also serves a resized copy at content-cdn.zameen.com/medium_<name>."""
    m = re.match(r"(https://content-cdn\.zameen\.com/)(?!medium_)([^/]+)$", url or "")
    return m.group(1) + "medium_" + m.group(2) if m else url


def amenities_from(features):
    out = []
    for group in features or []:
        for v in group.get("values") or []:
            val, title = v.get("value"), (v.get("title") or "").strip()
            if not title or val is False or val is None or title.lower().startswith("nearby "):
                continue  # "Nearby schools" etc. are claims about the area; nearby places come from OpenStreetMap
            if isinstance(val, str) and val.strip().lower() in SKIP_FEATURE_VALUES:
                continue
            if isinstance(val, (int, float)) and not isinstance(val, bool) and val <= 0:
                continue
            if isinstance(val, str) and val.strip().lower() not in ("yes", "true") and title.lower() not in val.lower():
                title = f"{title}: {val.strip()}"  # e.g. "Electricity Backup: Generator", "Parking Spaces: 2"
            out.append(title)
    return list(dict.fromkeys(out))


def parse_project(page_html, url):
    """Project page -> dict in the shape build_city.py expects, or None when the page holds no project data."""
    data = project_data(page_html)
    if not data:
        return None
    ov = data.get("overview") or {}
    loc = data.get("location_data") or {}
    hl = data.get("highlights") or {}
    lat = _num(ov.get("latitude") or loc.get("latitude"))
    lng = _num(ov.get("longitude") or loc.get("longitude"))

    units, kinds, by_bhk = [], [], {}
    for pt in data.get("property_types") or []:
        type_title = ((pt.get("property_type") or {}).get("type_title")) or pt.get("name")
        kind = kind_for_type(type_title)
        kinds.append(kind)
        for o in pt.get("offering") or []:
            unit = (o.get("area_unit") or "square_feet").lower()
            lo, hi = to_sqft(o.get("min_area"), unit), to_sqft(o.get("max_area"), unit)
            beds = _bedrooms(o)
            if kind not in ("apartment", "villa", "builder floor"):
                beds = None  # plots and shops have no bedrooms
            size_txt = _size_label(o.get("min_area"), unit)
            if _num(o.get("max_area")) and _num(o.get("max_area")) != _num(o.get("min_area")):
                size_txt += " to " + _size_label(o.get("max_area"), unit)
            pmin, pmax = _num(o.get("min_price")), _num(o.get("max_price"))
            units.append({"bhk": beds, "sqft": lo, "sqft_max": hi if hi and hi != lo else None, "kind": kind, "type": type_title,
                          "title": (o.get("title") or type_title or "").strip(), "size_text": size_txt,
                          "price_min": pmin, "price_max": pmax})
            if beds and (pmin or pmax):
                b = by_bhk.setdefault(beds, {"price_min": None, "price_max": None, "n": 0, "plan_images": []})
                b["price_min"] = min(x for x in (b["price_min"], pmin or pmax) if x)
                b["price_max"] = max(x for x in (b["price_max"], pmax or pmin) if x)
                b["n"] += 1

    plans = {}
    for fp in data.get("floor_plans") or []:
        for cat in fp.get("floor_plan_categories") or []:
            name = (cat.get("floor_plan_name") or "Floor plan").strip()
            urls = [m["url"] for m in cat.get("media") or [] if m.get("url")]
            if urls:
                plans.setdefault(name, []).extend(urls)
                mb = re.search(r"(\d+)\s*bed", name, re.I)
                if mb and int(mb.group(1)) in by_bhk:
                    by_bhk[int(mb.group(1))]["plan_images"].extend(urls)

    imgs = []
    for m in ((data.get("project_images") or {}).get("media") or [])[:8]:
        if m.get("url"):
            imgs.append({"thumb": _cdn_thumb(m["url"]), "full": m["url"]})

    types = [t.get("en") for t in ov.get("property_types") or [] if t.get("en")]
    beds = sorted({u["bhk"] for u in units if u["bhk"]})
    config = (", ".join(map(str, beds)) + " Bed " if beds else "") + ", ".join(types)
    kinds = [k for k in KIND_ORDER if k in kinds] or [kind_for_type(types[0]) if types else "other"]
    locality = loc.get("name")
    crumbs = [b.get("title") for b in data.get("bread_crumbs") or [] if b.get("title")]

    return {
        "mb_id": f"z{ov.get('id')}",
        "zameen_id": ov.get("id"),
        "name": (ov.get("title") or "").strip(),
        "developer": None,  # Zameen renders the developer card client-side; the id alone is not a name
        "developer_id": ov.get("developer_id"),
        "marketed_by": (data.get("marketing_agency") or {}).get("title"),
        "locality": locality,
        "locality_path": loc.get("location_key"),
        "city": loc.get("city_name") or (crumbs[1] if len(crumbs) > 1 else None),
        "lat": lat, "lng": lng,
        "status": None,
        "possession": hl.get("possession") or None,
        "approval": hl.get("authority_approval") or None,
        "approachability": hl.get("approachability") or None,
        "rera_id": None,
        "units": None, "towers": None, "acres": None,
        "price_min": _num((ov.get("price_range") or {}).get("min_price") or ov.get("min_price")),
        "price_max": _num((ov.get("price_range") or {}).get("max_price") or ov.get("max_price")),
        "prop_types": ", ".join(types),
        "kind": kinds[0],
        "kinds": kinds,
        "config_text": config.strip(", ") or None,
        "amenities": amenities_from(data.get("project_features")),
        "configs": {"units": units, "by_bhk": by_bhk},
        "plans": plans,
        "brochure_url": None,
        "images": imgs,
        "description": _text(ov.get("description")),
        "videos": [v.get("url").strip() for v in data.get("project_videos") or [] if v.get("url")][:3],
        "walkthrough_3d": [w.get("url_3d") for w in data.get("walkthrough_3d") or [] if w.get("url_3d")],
        "verified_by_portal": bool(ov.get("is_verified")),
        "updated": (ov.get("updatedAt") or "")[:10] or None,
        "url": url,
    }


def parse_list_markdown(md):
    """Cards on a rendered Lahore list page (markdown) -> [{name, loc, url}]; the total from 'Showing a - b of N'."""
    cards = re.findall(r"\*\*([^*]+)\*\* \\\n\\\n\*\*([^*]+)\*\*.*?\]\((https://www\.zameen\.com/new-projects/[^\s]+?-\d+/)\)", md or "", re.S)
    total = re.search(r"of\s*(\d+)\s*projects found", re.sub(r"\s+", " ", md or ""))
    return [{"name": n.strip(), "loc": l.strip(), "url": u} for n, l, u in cards], int(total.group(1)) if total else None
