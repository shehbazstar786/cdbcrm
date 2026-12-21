"""Polite, cached, resumable Zameen.com new-projects crawler (Pakistan cities, Lahore first).

usage: python zameen_crawl.py list <city>      # every list page -> out/<city>/zameen_index.json
       python zameen_crawl.py projects <city>  # every project page -> out/<city>/projects.json

List pages are drawn in the browser by JavaScript, so they are fetched through Firecrawl
(set FIRECRAWL_API_KEY). Project pages carry their data in the HTML (__NEXT_DATA__) and are fetched
directly, falling back to Firecrawl when Zameen answers with a bot check. If a page still shows a
check, it is skipped and reported, never worked around.
<city> is a key in data/cities.json with "source": "zameen" and "zameen" set to the list slug (e.g. "lahore-1").
"""
import gzip
import hashlib
import json
import os
import pathlib
import sys
import time
import urllib.request

import zameen_parse

ROOT = pathlib.Path(__file__).parent
CACHE = ROOT / "cache" / "zameen"
CITIES = json.loads((ROOT.parent / "data" / "cities.json").read_text())
CITY = next((a for a in sys.argv[1:] if a in CITIES), "lahore")
CFG = CITIES[CITY]
OUT = ROOT / "out" / CITY
LIST_URL = "https://www.zameen.com/new-projects/" + CFG.get("zameen", "lahore-1") + "-1/?page={}"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
DELAY = 1.0


def _cache(key, fmt):
    CACHE.mkdir(parents=True, exist_ok=True)
    return CACHE / (hashlib.sha1(key.encode()).hexdigest() + f".{fmt}.gz")


def firecrawl(url, fmt, wait=0):
    key = os.environ.get("FIRECRAWL_API_KEY")
    if not key:
        return None
    body = {"url": url, "formats": [fmt], "onlyMainContent": False}
    if wait:
        body["waitFor"] = wait
    req = urllib.request.Request("https://api.firecrawl.dev/v2/scrape", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    res = json.loads(urllib.request.urlopen(req, timeout=120).read())
    return (res.get("data") or {}).get(fmt)


def fetch(url, fmt="rawHtml", wait=0):
    f = _cache(url, fmt)
    if f.exists():
        return gzip.decompress(f.read_bytes()).decode("utf-8", "ignore")
    text = None
    for attempt in range(3):
        try:
            if fmt == "rawHtml":
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                text = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "ignore")
                if not any(m in text for m in ("__NEXT_DATA__", "data-page=", "<urlset", "<sitemapindex")):
                    text = firecrawl(url, fmt) or text  # a bot check or a page drawn by JavaScript
            else:
                text = firecrawl(url, fmt, wait)
            break
        except Exception as e:  # network hiccup: back off and retry, then try Firecrawl
            print("  retry", attempt + 1, url, e, flush=True)
            time.sleep(5 * (attempt + 1))
            try:
                text = firecrawl(url, fmt, wait)
                break
            except Exception:
                pass
    time.sleep(DELAY)
    if text and len(text) > 2000:
        f.write_bytes(gzip.compress(text.encode("utf-8"), 9))
    return text


def crawl_list():
    if not os.environ.get("FIRECRAWL_API_KEY"):
        raise SystemExit("List pages are rendered by JavaScript: set FIRECRAWL_API_KEY (or write out/<city>/zameen_index.json by hand).")
    found, total, page = {}, None, 1
    while True:
        cards, t = zameen_parse.parse_list_markdown(fetch(LIST_URL.format(page), "markdown", wait=6000) or "")
        total = total or t
        for c in cards:
            found[c["url"]] = c
        print(f"list page {page}: {len(cards)} cards, {len(found)}/{total} projects", flush=True)
        if not cards and total and page * 12 >= total:
            break
        if total and len(found) >= total or page > 60:
            break
        page += 1
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "zameen_index.json").write_text(json.dumps(list(found.values()), indent=0))
    print("total reported", total, "collected", len(found))


def crawl_projects():
    index = json.loads((OUT / "zameen_index.json").read_text())
    out, missing = [], []
    for i, c in enumerate(index, 1):
        page = fetch(c["url"])
        p = zameen_parse.parse_project(page, c["url"]) if page else None
        if p:
            out.append(p)
        else:
            missing.append(c["url"])
        if i % 25 == 0 or i == len(index):
            print(f"project {i}/{len(index)} ({len(missing)} without data)", flush=True)
            (OUT / "projects.json").write_text(json.dumps(out, indent=0))
    if missing:
        print("pages without project data (bot check or removed):", *missing, sep="\n  ")


if __name__ == "__main__":
    {"list": crawl_list, "projects": crawl_projects}[sys.argv[1]]()
