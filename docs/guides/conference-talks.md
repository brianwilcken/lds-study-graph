# Collect general conference talks

[Documentation](../README.md#guides)

Run the following commands from the repository root after
[installing the dependencies](../../README.md#setup). Use the resulting
JSON files for [topic modeling](topic-modeling.md), [graph extraction](knowledge-graph.md),
or [passage indexing](qdrant.md).

## List and download talks

```bash
# List all available conferences
.venv/bin/python -m scraper list-conferences

# List talks in a specific conference
.venv/bin/python -m scraper list-talks 2026/04

# Scrape all talks and save to JSON
.venv/bin/python -m scraper scrape 2026/04 -o data/2026-04.json

# Scrape every talk across all years (1971-present)
.venv/bin/python -m scraper scrape-all -o data/all-talks.json

# Scrape only specific years
.venv/bin/python -m scraper scrape-all --years 2020,2021,2022 -o data/2020s.json

# Adjust request delay (default 1 second)
.venv/bin/python -m scraper --delay 2.0 scrape 2026/04 -o data/2026-04.json

# Run LDA topic modeling over scraped talks
.venv/bin/python -m scraper topics data/all-2026.json -k 8 -o data/topic-results/topics-2026.json

# Also generate an interactive pyLDAvis HTML visualization
.venv/bin/python -m scraper topics data/all-2026.json -k 8 --viz data/topic-results/topics-2026.html

# Combine multiple corpora and tune topic count / seed
.venv/bin/python -m scraper topics data/all-2026.json data/2026-04.json -k 15 --seed 7
```

> **Note:** Scraping all ~112 conferences (1971–2026) makes ~5,000+ requests.
> At the default 1-second delay that's roughly 1.5–2 hours. Be polite — consider
> a larger `--delay` and run it overnight.

## Output format

Each conference is saved as a JSON array where each object contains:

```json
{
  "title": "Introduction",
  "author": "Dallin H. Oaks",
  "session": "",
  "conference": "2026/04",
  "url": "https://www.churchofjesuschrist.org/study/general-conference/2026/04/11oaks?lang=eng",
  "body": "..."
}
```

## Notes

- The site uses ISO-8859-1 encoding; the client forces UTF-8.
- Talk pages are React-rendered but include useful `<meta>` and `<article>` tags server-side.
- Rate limiting is built in to avoid overwhelming the server.
