"""
Build the site's data file (docs/papers.json) from the full archive (data/papers.json).

The archive keeps every item ever scored, relevant or not, because score.py uses
it as a cache so nothing is paid for twice. The page only ever shows relevant
items and never shows abstracts, so the published file drops both: that takes
the download from about 21 MB to about 3 MB.

It also folds duplicates (the same paper picked up twice, e.g. from two feeds or
under two URLs) by normalized title, keeping the higher-scoring copy.
"""
import json
import re
import sys

from scanner import config as C

SRC = "data/papers.json"
DST = "docs/papers.json"
DIR_DST = "docs/directory.json"
DROP_FIELDS = {"abstract", "default_topic"}


def peer_review(p):
    """Peer-review status follows from where the item came from, not from the AI."""
    t, src, venue = p.get("source_type"), p.get("source", ""), p.get("venue") or p.get("source", "")
    if t == "journal":
        return "peer reviewed", f"Published in {venue}, a peer-reviewed journal."
    if t == "review":
        return "peer reviewed", f"A {src} systematic review, which goes through peer review."
    if t == "working_paper":
        return "not yet", f"A {src} working paper. It may later appear in a peer-reviewed journal."
    if t == "preprint":
        return "not yet", f"A preprint posted to {src}, which does not peer review."
    if src == "J-PAL":
        return "check", "A J-PAL summary of an evaluation. Check the underlying paper's status."
    return "not yet", f"A report from {src}, not a peer-reviewed journal."


def norm(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def main():
    with open(SRC) as f:
        data = json.load(f)
    papers = data.get("papers", [])

    best = {}
    for p in papers:
        if not p.get("relevant"):
            continue
        key = norm(p.get("title"))
        if not key:
            continue
        if key not in best or p.get("score", 0) > best[key].get("score", 0):
            best[key] = p

    slim = [{k: v for k, v in p.items() if k not in DROP_FIELDS}
            for p in best.values()]
    for p in slim:
        p["peer_review"], p["peer_review_note"] = peer_review(p)
        p["tier"] = C.tier(p.get("score"), C.RESEARCH_TIERS)
    slim.sort(key=lambda p: p.get("score", 0), reverse=True)

    if not slim:
        sys.exit("ERROR: publish produced zero relevant papers; refusing to overwrite the site data")

    out = {k: v for k, v in data.items() if k != "papers"}
    out["count"] = len(slim)
    out["archive_count"] = len(papers)
    out["papers"] = slim
    with open(DST, "w") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"  [publish] {len(slim)} relevant papers (of {len(papers)} scored) -> {DST}")
    write_directory(papers, out.get("generated_at"))


def write_directory(papers, generated_at):
    """Every paper the radar has read, relevant or not, for the directory tab.

    Rows are short arrays, not objects, to keep the file small:
    [title, authors, source, published, url, date added, on the radar (1/0)].
    Duplicates fold by title, keeping the copy that made the radar.
    """
    rows = {}
    for p in papers:
        key = norm(p.get("title"))
        if not key:
            continue
        on = 1 if p.get("relevant") else 0
        if key in rows and rows[key][6] >= on:
            continue
        authors = p.get("authors") or ""
        if len(authors) > 90:
            authors = authors[:90].rsplit(",", 1)[0] + " et al."
        rows[key] = [p.get("title", "").strip(), authors, p.get("source") or "",
                     p.get("published") or "", p.get("url") or "",
                     p.get("scored_at") or "", on]
    out = sorted(rows.values(), key=lambda r: (r[5], r[3], r[0]), reverse=True)
    with open(DIR_DST, "w") as f:
        json.dump({"generated_at": generated_at, "count": len(out),
                   "on_radar": sum(r[6] for r in out), "papers": out},
                  f, ensure_ascii=False, separators=(",", ":"))
    print(f"  [publish] {len(out)} papers in the directory -> {DIR_DST}")


if __name__ == "__main__":
    main()
