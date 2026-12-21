"""Parse Graana.com (Pakistan) search pages and area guides.

A Graana search page is a Next.js page: props.pageProps.properties holds 30 listings with area id and name,
purpose (buy or rent), subtype (house, flat, upperPortion, lowerPortion, plot...), price, size and unit, beds.
We keep only what describes the home and where it is. Names and phone numbers of the people who posted the
listing are never stored.

An area guide (graana.com/area/<id>/<slug>/) carries the area's coordinates (props.pageProps.areaGuide.lat/lon).
"""
import json
import re

SQFT = {"marla": 225.0, "kanal": 4500.0, "sq. ft.": 1.0, "sqft": 1.0, "sq. yd.": 9.0, "sqyd": 9.0, "sq. m.": 10.7639, "acre": 43560.0}
HOME = {"house": "villa", "flat": "apartment", "upperPortion": "portion", "lowerPortion": "portion", "farmHouse": "villa",
        "penthouse": "apartment", "room": "room", "plot": "plot", "residentialPlot": "plot", "plotFile": "plot"}


def _next(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html or "", re.S)
    return json.loads(m.group(1)) if m else None


def _num(v):
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def to_sqft(size, unit):
    s, u = _num(size), (unit or "").strip().lower()
    return round(s * SQFT[u], 1) if s and u in SQFT else None


def parse_search(html):
    """-> (listings, total). Listings: {id, url, purpose, home, subtype, area_id, area, price, size, unit, sqft, beds, baths, posted}."""
    d = _next(html)
    if not d:
        return None, None
    pp = (d.get("props") or {}).get("pageProps") or {}
    urls = {m.group(2): m.group(1) for m in re.finditer(r'(https://www\.graana\.com/property/[a-z0-9-]+-(\d+)/)', html)}
    out = []
    for p in pp.get("properties") or []:
        if str((p.get("city") or {}).get("id") or p.get("cityId")) != "2":  # 2 = Lahore on Graana
            continue
        beds = p.get("bed") if isinstance(p.get("bed"), int) and p.get("bed") > 0 else None
        out.append({"id": str(p.get("id")), "url": urls.get(str(p.get("id"))) or f"https://www.graana.com/property/{p.get('id')}/",
                    "purpose": "rent" if p.get("purpose") == "rent" else "buy", "subtype": p.get("subtype"),
                    "home": HOME.get(p.get("subtype"), "other"), "area_id": (p.get("area") or {}).get("id") or p.get("areaId"),
                    "area": ((p.get("area") or {}).get("name") or "").strip(), "price": _num(p.get("price")),
                    "size": _num(p.get("size")), "unit": p.get("sizeUnit"), "sqft": to_sqft(p.get("size"), p.get("sizeUnit")),
                    "beds": beds, "baths": p.get("bath") if isinstance(p.get("bath"), int) and p.get("bath") > 0 else None,
                    "furnished": p.get("furnished"), "posted": (p.get("createdAt") or "")[:10]})
    return out, pp.get("propertiesCount")


def parse_area(html):
    """Area guide -> {id, name, lat, lng, parent_id, sale_count, rent_count, description} or None."""
    d = _next(html)
    ag = ((d or {}).get("props") or {}).get("pageProps", {}).get("areaGuide") if d else None
    if not ag:
        return None
    an = ag.get("analytics") or {}
    return {"id": ag.get("id"), "name": ag.get("name"), "lat": _num(ag.get("lat")), "lng": _num(ag.get("lon")), "city": ag.get("city_name"),
            "parent_id": ag.get("parent_id"), "sale_count": an.get("total_properties_sale"), "rent_count": an.get("total_properteis_rent"),
            "description": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", ag.get("description") or "")).strip()[:600] or None}
