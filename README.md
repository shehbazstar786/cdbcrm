# FPN Property Map · Lahore

Friends Property Network ka Lahore property map (www.friendspropertynetwork.com · 0322-4222522).
Based on Ghar Map by Abdullah Ibn Talha (MIT License), used with permission.

Bahria Town (all sectors), Bahria Orchard, Lake City and Al Kabir Town listings refreshed from Graana on 21 December 2026.

## Original README: Ghar Map

Every housing society in Lahore on one map. Pick rent or buy, your budget, bedrooms and what you want nearby, and watch the societies that fit light up. Every number links to where it came from.

Made by Abdullah Ibn Talha.

## What is on the map

- **Societies** from two lists joined together: the Lahore Development Authority's list of approved private housing schemes (approval stage, date, approved area, plot counts, blocks, mortgage status) and every area that has homes listed on Graana.com (DHA, Bahria Town, Johar Town, Wapda Town, Allama Iqbal Town blocks and hundreds more).
- **Rents and prices**: medians of live Graana listings in each society, by number of bedrooms (houses, flats and upper or lower portions together), with the range and how many listings each number comes from.
- **New projects** from Zameen.com: flats, houses, townhouses and plot schemes, with the developer's list price per bedroom count, sizes in marla and sq ft, LDA approval and possession as listed, floor plans and 3D walkthroughs.
- **Nearby places** from OpenStreetMap: parks, Orange Line and rail stations, schools, hospitals, malls and supermarkets, with the distance to the nearest of each.

## What the colours mean

- **Coral**: fits your search.
- **Mustard**: probably fits (estimated, with the working shown).
- **Beige**: not enough data to say (for example, no rent listings in that society for the bedrooms you picked). Never shown as a fit.
- **Pale cream**: does not fit.

## How the numbers are made

- A rent or price is the **median of live listings** in that society for that number of bedrooms. Listings that look mistyped (far from the same home nearby, or a rent and price that cannot both be right) are marked **⚠**, shown, and left out of filters.
- Where a society has listings for sale but none for rent (or the other way round), the site shows **our estimate, marked "~"**, with its working: rent ≈ price × the rental yield measured on Lahore societies that have both.
- New-project prices are **developer list prices**, labelled as such, never mixed with listing medians.
- Sizes: 1 marla = 225 sq ft, 1 kanal = 4,500 sq ft (the convention Lahore portals use). The printed size is kept on every unit.
- **Placing societies**: a society sits where its Graana area guide puts it, or where an OpenStreetMap place with exactly the same name is. Societies that cannot be placed reliably (many small LDA schemes) are counted on the site and left off the map rather than guessed. Shapes on the map are drawn for visibility only; they are not boundaries.

## Run it

```bash
# site
cd web && npm install && npm run dev        # http://localhost:5173

# tests
cd pipeline && python3 -m pytest -q
cd web && npx vitest run --root .. cli web/src
```

## Put it online with Vercel (free)

1. Push this folder to a GitHub repository (or skip GitHub and run `npx vercel deploy --prod` from this folder).
2. In Vercel: **Add New → Project**, import the repository. Leave **Root Directory** as the repository root and the framework as **Other**: `vercel.json` already sets the install (`cd web && npm ci`), build (`cd web && npm run build`), output folder (`web/dist`) and the `/mcp` function (`api/mcp.js`).
3. Deploy. You get `https://<project>.vercel.app`.

The Hobby plan is free for personal, non-commercial sites. Traffic above its monthly limits pauses the site until the next cycle, so watch **Usage** in the dashboard if the link spreads.

## Or put it on Netlify (free)

1. Push this folder to a GitHub repository.
2. In Netlify: **Add new site → Import an existing project**, pick the repository. `netlify.toml` already sets the build (`cd web && npm ci && npm run build`), the publish folder (`web/dist`) and the function folder.
3. Deploy. The site is static; the only function is `/mcp`, the Claude connector below.

No build server needed? Run `cd web && npm run build` and drag `web/dist` onto Netlify's deploy page (the `/mcp` connector needs the Git deploy).

## Or put it on Cloudflare Pages (free, no traffic limit)

Netlify's free plan is capped at 300 credits a month and pauses the site when they run out. Cloudflare Pages' free plan has unlimited bandwidth and requests.

1. Push this folder to GitHub.
2. In Cloudflare: **Workers & Pages → Create → Pages → Connect to Git**, pick the repository.
3. Set **Root directory** `web`, **Build command** `npm run build`, **Build output** `dist`. Deploy.

The `/mcp` connector works there too (`web/functions/mcp.js`).

## Refresh the data

Listings change daily; re-run this every week or two.

```bash
cd pipeline
export FIRECRAWL_API_KEY=...                 # list pages are drawn by JavaScript
python3 graana_crawl.py lahore               # sale and rent listings + area guides -> out/lahore/graana_*.json
python3 zameen_crawl.py list lahore          # new projects -> out/lahore/zameen_index.json
python3 zameen_crawl.py projects lahore      # -> out/lahore/projects.json
python3 lda_fetch.py                         # LDA approved schemes -> out/lahore/lda_schemes.json
python3 osm_fetch.py pois lahore             # parks, stations, schools, hospitals, malls
python3 lahore_societies.py                  # join LDA + Graana + OpenStreetMap -> out/lahore/societies.json
python3 build_city.py lahore                 # -> web/public/data/lahore*.json and CSVs
```

The crawlers are polite (one request at a time, cached, resumable). If a site answers with a "security check" page, that page is skipped and listed; the crawler never tries to get past it. Names and phone numbers of people who post listings are never stored.

## Use it inside Claude (connector)

After deploying, add a custom connector in Claude with the URL `https://<your-site>/mcp` (for example `https://ghar-map.vercel.app/mcp`), then ask things like "2 bed to rent in Johar Town under Rs 60k near a park" or "which LDA-approved societies on Raiwind Road have 5 marla houses to rent". Tools: `search_societies`, `breakdown`, `list_localities`, `get_society`, `compare_societies`.

## Search from a terminal

```bash
node cli/gharmap.mjs --data web/public/data/lahore.json --rent --bhk 2,3 --max-rent 80k
```

## Change the name or colours

- Name, tagline and credit: `web/src/brand.js`
- Colours and fonts: the `:root` tokens at the top of `web/src/style.css`, and the map colours in `web/src/map.js` (`COLORS` and `THEMES`)
- Logo: the inline SVG in `web/index.html` and `web/public/favicon.svg`

## Sources

Graana.com (listings and area guides), Lahore Development Authority (approved private housing schemes), Zameen.com (new-project pages), OpenStreetMap contributors (ODbL), OpenFreeMap (map tiles), Esri World Imagery (satellite basemap). Prices and rents are as listed on those sites on the date of the last refresh; check the listing before you act on it.

## Licence

MIT. See `LICENSE`. The map and filter engine started from Flat Finder (github.com/kairothq/flat-finder, MIT).
