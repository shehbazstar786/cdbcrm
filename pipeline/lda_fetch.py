"""LDA's list of approved private housing schemes (https://lda.gop.pk/approved-schemes).

usage: python lda_fetch.py  -> out/lahore/lda_schemes.json
The page embeds the full list as JSON in its data-page attribute (Inertia.js); we read that, nothing else.
"""
import html
import json
import pathlib
import re

from zameen_crawl import fetch

OUT = pathlib.Path(__file__).parent / "out" / "lahore"


def parse(page):
    m = re.search(r'data-page="([^"]+)"', page or "")
    if not m:
        return []
    schemes = json.loads(html.unescape(m.group(1)))["props"].get("schemes") or []
    for s in schemes:  # the page stores some names as UTF-8 read as Latin-1
        for k, v in list(s.items()):
            if isinstance(v, str):
                try:
                    s[k] = v.encode("latin-1").decode("utf-8")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
    return schemes


if __name__ == "__main__":
    schemes = parse(fetch("https://lda.gop.pk/approved-schemes"))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "lda_schemes.json").write_text(json.dumps(schemes, indent=0, ensure_ascii=False))
    print("approved schemes:", len(schemes))
