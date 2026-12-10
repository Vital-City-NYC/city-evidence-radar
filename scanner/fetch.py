"""
Fetch candidate research items from all configured sources.

Every fetcher is wrapped so one failing source never aborts the run.
Output: a list of normalized dicts (see normalize()).
"""
import hashlib
import re
import sys
import time
import warnings
from datetime import datetime, timezone

import feedparser
import requests

warnings.filterwarnings("ignore")

sys.path.insert(0, ".")
from scanner import config as C

HEADERS = {"User-Agent": C.UA}


PROBLEMS = []   # sources that failed or came back empty this run


def log(msg):
    print(f"  [fetch] {msg}", flush=True)
    # A source that errors or returns nothing is broken, not quiet: these feeds
    # always list their latest items. Record it so run.sh can fail the run
    # (after publishing what did come in) and GitHub emails Josh.
    if " FAIL " in f" {msg} " or re.search(r": 0$", msg):
        PROBLEMS.append(msg)


def clean(text):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)          # strip HTML tags
    text = re.sub(r"\s+", " ", text)              # collapse whitespace
    return text.strip()


def make_id(url, title):
    return hashlib.sha1((url or title).encode("utf-8")).hexdigest()[:16]


def normalize(title, authors, abstract, url, published, source, source_type,
              doi=None, venue=None, default_topic=None):
    return {
        "id": make_id(url, title),
        "title": clean(title),
        "authors": authors or "",
        "abstract": clean(abstract),
        "url": url,
        "doi": doi,
        "published": published,        # ISO date string or None
        "source": source,             # e.g. "NBER", "arXiv", journal name
        "source_type": source_type,   # working_paper | preprint | journal | review | think_tank
        "venue": venue or source,
        "default_topic": default_topic,
    }


# ---------------------------------------------------------------------------
def fetch_arxiv():
    out = []
    cats = "+OR+".join(f"cat:{c}" for c in C.ARXIV_CATEGORIES)
    url = (f"http://export.arxiv.org/api/query?search_query={cats}"
           f"&sortBy=submittedDate&sortOrder=descending&max_results={C.ARXIV_MAX}")
    d = feedparser.parse(url, request_headers=HEADERS)
    for e in d.entries:
        authors = ", ".join(a.get("name", "") for a in e.get("authors", []))
        published = e.get("published", "")[:10] or None
        link = e.get("link", "")
        out.append(normalize(e.get("title"), authors, e.get("summary"),
                             link, published, "arXiv", "preprint"))
    log(f"arXiv: {len(out)}")
    return out


def fetch_nber():
    out = []
    d = feedparser.parse(C.NBER_FEED, request_headers=HEADERS)
    for e in d.entries:
        title = e.get("title", "")
        authors = ""
        # NBER titles look like "Paper Title -- by Author A, Author B"
        if " -- by " in title:
            title, authors = title.split(" -- by ", 1)
        published = None
        if e.get("published_parsed"):
            published = time.strftime("%Y-%m-%d", e.published_parsed)
        out.append(normalize(title, authors, e.get("description"),
                             e.get("link", ""), published, "NBER", "working_paper"))
    if out:
        log(f"NBER: {len(out)}")
        return out
    # Since Dec. 8, 2026 the RSS address has served an HTML page instead of a
    # feed. NBER registers a DOI (prefix 10.3386) for every working paper, so
    # fall back to Crossref, which the radar already uses for journals.
    # Crossref lags the RSS by a few weeks, so this is a fallback only.
    print("  [fetch] NBER RSS empty; trying Crossref", flush=True)
    out = fetch_nber_crossref()
    if out:
        log(f"NBER (via Crossref): {len(out)}")
    else:
        # Both routes empty: say so in the log, but one missing source is not
        # worth failing the whole run over. (Deliberately not passed to log(),
        # which would record it as a problem.)
        print("  [fetch] NBER: nothing from RSS or Crossref; skipped this run",
              flush=True)
    return out


def fetch_nber_crossref():
    out = []
    url = ("https://api.crossref.org/prefixes/10.3386/works"
           f"?rows={C.NBER_CROSSREF_ROWS}&sort=created&order=desc&filter=type:report"
           "&select=title,author,abstract,DOI,created")
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        items = r.json().get("message", {}).get("items", [])
    except Exception as e:
        print(f"  [fetch] NBER via Crossref errored: {e}", flush=True)
        return out
    for it in items:
        title = (it.get("title") or [""])[0]
        doi = it.get("DOI", "")
        m = re.search(r"/(w\d+)$", doi)
        if not title or not m:
            continue
        authors = ", ".join(
            f"{a.get('given','')} {a.get('family','')}".strip()
            for a in it.get("author", []) if a.get("family"))
        published = (it.get("created", {}).get("date-time") or "")[:10] or None
        # Same link shape the RSS used, so a paper keeps one id whichever
        # route it arrived by and is never scored twice.
        link = f"https://www.nber.org/papers/{m.group(1)}#fromrss"
        out.append(normalize(title, authors, it.get("abstract"), link,
                             published, "NBER", "working_paper", doi=doi))
    return out


def fetch_crossref():
    out = []
    cutoff = (datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    for name, issn, topic in C.JOURNALS:
        try:
            url = (f"https://api.crossref.org/journals/{issn}/works"
                   f"?rows={C.CROSSREF_ROWS}&sort=published&order=desc"
                   f"&select=title,author,abstract,DOI,URL,published")
            r = requests.get(url, headers=HEADERS, timeout=30)
            items = r.json().get("message", {}).get("items", [])
            n = 0
            for it in items:
                title = (it.get("title") or [""])[0]
                if not title:
                    continue
                authors = ", ".join(
                    f"{a.get('given','')} {a.get('family','')}".strip()
                    for a in it.get("author", []) if a.get("family"))
                pub = it.get("published", {}).get("date-parts", [[None]])[0]
                published = "-".join(f"{p:02d}" if i else str(p)
                                     for i, p in enumerate(pub) if p) if pub and pub[0] else None
                doi = it.get("DOI")
                link = it.get("URL") or (f"https://doi.org/{doi}" if doi else "")
                out.append(normalize(title, authors, it.get("abstract"), link,
                                     published, name, "journal", doi=doi,
                                     venue=name, default_topic=topic))
                n += 1
            log(f"Crossref {name}: {n}")
            time.sleep(0.4)  # be polite to the public API
        except Exception as e:
            log(f"Crossref {name}: FAIL {e}")
    return out


def fetch_rss():
    out = []
    for name, url, stype in C.RSS_FEEDS:
        try:
            d = feedparser.parse(url, request_headers=HEADERS)
            n = 0
            for e in d.entries:
                authors = ", ".join(a.get("name", "") for a in e.get("authors", [])) \
                    if e.get("authors") else e.get("author", "")
                published = None
                if e.get("published_parsed"):
                    published = time.strftime("%Y-%m-%d", e.published_parsed)
                body = e.get("summary") or e.get("description") or ""
                out.append(normalize(e.get("title"), authors, body,
                                     e.get("link", ""), published, name, stype))
                n += 1
            log(f"RSS {name}: {n}")
        except Exception as e:
            log(f"RSS {name}: FAIL {e}")
    return out


def fetch_worldbank():
    out = []
    try:
        r = requests.get(C.WORLDBANK_API, headers=HEADERS, timeout=40)
        docs = r.json().get("documents", {})
        for k, it in docs.items():
            if k == "facets":
                continue
            title = it.get("display_title", "")
            if not title:
                continue
            abs = it.get("abstracts", {})
            abstract = ""
            if isinstance(abs, dict):
                abstract = (abs.get("cdata!") or next(iter(abs.values()), "")) if abs else ""
                if isinstance(abstract, dict):
                    abstract = abstract.get("cdata!", "")
            published = (it.get("docdt", "") or "")[:10] or None
            # authors arrive as {"0": {"author": "Last, First"}, ...}
            names = []
            au = it.get("authors") or {}
            for v in (au.values() if isinstance(au, dict) else []):
                n = (v or {}).get("author", "") if isinstance(v, dict) else ""
                if "," in n:
                    last, first = n.split(",", 1)
                    n = f"{first.strip()} {last.strip()}"
                if n.strip():
                    names.append(n.strip())
            out.append(normalize(title, ", ".join(names), abstract, it.get("url", ""),
                                 published, "World Bank", "working_paper"))
    except Exception as e:
        log(f"World Bank: FAIL {e}")
    log(f"World Bank: {len(out)}")
    return out


def fetch_osf():
    out = []
    try:
        r = requests.get(C.OSF_API, headers=HEADERS, timeout=40)
        for it in r.json().get("data", []):
            a = it.get("attributes", {})
            title = a.get("title", "")
            if not title:
                continue
            published = (a.get("date_published", "") or "")[:10] or None
            link = it.get("links", {}).get("html", "")
            contribs = it.get("embeds", {}).get("contributors", {}).get("data", [])
            names = [c.get("embeds", {}).get("users", {}).get("data", {})
                      .get("attributes", {}).get("full_name", "")
                     for c in contribs
                     if c.get("attributes", {}).get("bibliographic", True)]
            authors = ", ".join(n for n in names if n)
            out.append(normalize(title, authors, a.get("description", ""), link,
                                 published, "SocArXiv", "preprint"))
    except Exception as e:
        log(f"SocArXiv: FAIL {e}")
    log(f"SocArXiv: {len(out)}")
    return out


def fetch_all():
    items = []
    for fn in (fetch_arxiv, fetch_nber, fetch_crossref, fetch_rss,
               fetch_worldbank, fetch_osf):
        try:
            items += fn()
        except Exception as e:
            log(f"{fn.__name__}: FAIL {e}")
    # dedupe by id
    seen, uniq = set(), []
    for it in items:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        uniq.append(it)
    log(f"TOTAL unique: {len(uniq)}")
    return uniq


if __name__ == "__main__":
    import json
    data = fetch_all()
    with open("data/raw.json", "w") as f:
        json.dump(data, f, indent=2)
    print(f"Wrote {len(data)} items to data/raw.json")
    import os
    os.makedirs("logs", exist_ok=True)
    with open("logs/fetch_problems.txt", "w") as f:
        f.write("\n".join(PROBLEMS))
    if PROBLEMS:
        print(f"  [fetch] WARNING: {len(PROBLEMS)} source(s) failed or returned nothing")
