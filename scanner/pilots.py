"""
"Being tried" stream: new policies and programs that cities (and counties, states,
school districts, police departments, transit agencies) are piloting or launching,
especially ones research has not yet tested.

fetch -> AI read (Claude Haiku) -> data/pilots.json (archive and cache) ->
docs/pilots.json (pilots only, duplicates folded).

Sources are open RSS feeds: Google News searches for pilot and launch language
(United States and United Kingdom editions) plus policy and solutions outlets.
Each item is read from its headline and feed summary only, so every card links to
the original reporting.

Usage: python3 -m scanner.pilots            (weekly: last 7 days of news searches)
       PILOTS_WINDOW=30d python3 -m scanner.pilots   (one-time seed)
"""
import json
import os
import re
import sys
import time
import urllib.parse
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed

import feedparser
import requests

warnings.filterwarnings("ignore")
sys.path.insert(0, ".")
from scanner import config as C
from scanner.fetch import clean, make_id
from scanner.score import API_URL, EFFORT, MODEL, TOPICS, get_api_key, response_text

UA = {"User-Agent": "Mozilla/5.0 (compatible; city-evidence-radar/1.0)"}
ARCHIVE = "data/pilots.json"
SITE = "docs/pilots.json"
WINDOW = os.environ.get("PILOTS_WINDOW", "7d")


def gnews(q, edition="US"):
    loc = {"US": "hl=en-US&gl=US&ceid=US:en", "GB": "hl=en-GB&gl=GB&ceid=GB:en"}[edition]
    return f"https://news.google.com/rss/search?{loc}&q=" + urllib.parse.quote(f"{q} when:{WINDOW}")


# (label, url). Google News searches catch local coverage of pilots anywhere;
# the outlets cover city policy, justice, housing, schools and transit directly.
SEARCHES = [
    ("Google News", gnews('"pilot program" city')),
    ("Google News", gnews('"pilot program" police OR violence OR "public safety"')),
    ("Google News", gnews('"pilot program" homeless OR housing OR eviction')),
    ("Google News", gnews('"pilot program" school OR students OR youth')),
    ("Google News", gnews('"pilot program" transit OR traffic OR streets')),
    ("Google News", gnews('mayor launches pilot')),
    ("Google News", gnews('"first city" to launch OR pilot OR try')),
    ("Google News", gnews('city "new program" crime OR overdose OR "mental health"')),
    ("Google News", gnews('council "pilot scheme"', "GB")),
    ("Google News", gnews('city trial "new approach" crime OR housing OR transport', "GB")),
]
OUTLETS = [
    ("Route Fifty", "https://www.route-fifty.com/rss/all/"),
    ("Smart Cities Dive", "https://www.smartcitiesdive.com/feeds/news/"),
    ("Cities Today", "https://cities-today.com/feed/"),
    ("Reasons to be Cheerful", "https://reasonstobecheerful.world/feed/"),
    ("The Trace", "https://www.thetrace.org/feed/"),
    ("Stateline", "https://stateline.org/feed/"),
    ("National League of Cities", "https://www.nlc.org/feed/"),
    ("OECD Observatory of Public Sector Innovation", "https://oecd-opsi.org/feed/"),
    ("Eurocities", "https://eurocities.eu/latest/feed/"),
    ("Shelterforce", "https://shelterforce.org/feed/"),
    ("The Marshall Project", "https://www.themarshallproject.org/rss/recent.rss"),
    ("Streetsblog USA", "https://usa.streetsblog.org/feed"),
    ("Results for America", "https://results4america.org/feed/"),
    ("The 74", "https://www.the74million.org/feed/"),
    ("Chalkbeat", "https://www.chalkbeat.org/arc/outboundfeeds/rss/"),
]
SOURCE_SUMMARY = ("Google News searches for pilot and launch coverage (United States and "
                  "United Kingdom), " + ", ".join(n for n, _ in OUTLETS))

STAGES = ["proposed", "approved", "pilot running", "launched", "expanding", "ended"]
EVALUATION = ["randomized evaluation", "independent evaluation", "agency tracking results",
              "early results reported", "none mentioned"]
RESEARCH = ["none known", "early or mixed", "well studied"]

PROBLEMS = []


def log(msg):
    print(f"  [pilots] {msg}", flush=True)


def fetch():
    items = []
    for name, url in SEARCHES + OUTLETS:
        try:
            d = feedparser.parse(url, request_headers=UA)
            n = 0
            for e in d.entries:
                title = clean(e.get("title", ""))
                outlet = name
                if name == "Google News":
                    src = (e.get("source") or {}).get("title")
                    if src:
                        outlet = src
                        title = re.sub(r"\s+-\s+" + re.escape(src) + r"\s*$", "", title)
                summary = clean(re.sub(r"<[^>]+>", " ", e.get("summary", "")))
                if summary.lower().startswith(title.lower()[:40]):
                    summary = ""   # Google News summaries just repeat the headline
                pub = None
                if e.get("published_parsed"):
                    pub = time.strftime("%Y-%m-%d", e.published_parsed)
                link = e.get("link", "")
                items.append({"id": make_id(link, title), "title": title, "summary_raw": summary[:1500],
                              "url": link, "outlet": outlet, "feed": name, "published": pub})
                n += 1
            if n == 0 and name != "Google News":
                PROBLEMS.append(f"{name}: 0")
            log(f"{name}: {n}")
        except Exception as ex:
            PROBLEMS.append(f"{name}: FAIL {ex}")
            log(f"{name}: FAIL {ex}")
    if not any(i["feed"] == "Google News" for i in items):
        PROBLEMS.append("Google News searches: 0")
    seen, uniq = set(), []
    for it in items:
        k = re.sub(r"[^a-z0-9]+", " ", it["title"].lower()).strip()
        if it["id"] in seen or k in seen:
            continue
        seen.update({it["id"], k})
        uniq.append(it)
    log(f"TOTAL unique: {len(uniq)}")
    return uniq


PROMPT = """You scan news for a New York City civic-journalism outlet. You are looking for \
NEW policies, programs or practices that a city, county, state, national government, \
school district, police department, transit agency or housing authority (or a nonprofit \
working with one) is piloting, launching or has formally approved, especially ideas that \
research has not yet tested. Public safety matters most, but housing, transit, health, \
schools, economic mobility, city services and environment count too.

You have only a headline and a short feed summary. Judge accordingly and do not invent details.

HEADLINE: {title}
OUTLET: {outlet}
DATE: {published}
SUMMARY: {summary}

Return ONLY a JSON object (no prose, no markdown fence) with these keys:
- "is_pilot": true ONLY if the item reports a specific, concrete program or policy that a \
government body (or partner) has launched, is piloting, has approved or is expanding. \
False for: campaign promises, advocacy, opinion, lawsuits and court rulings, national \
politics, crime incidents, routine budgets or staffing, ribbon-cuttings for ordinary \
buildings, private products with no government role, and long-running programs that are \
only mentioned in passing.
- "program": a short name for the program, e.g. "Civilian crisis response teams".
- "place": where it is happening, e.g. "Denver, Colorado" or "Birmingham, England", or "Unknown". No notes.
- "country": the country name only, e.g. "United States", "United Kingdom", or "Unknown". No notes.
- "level": one of ["city", "county", "state", "national", "school district", "agency", "other"].
- "idea": one sentence stating the idea in a way another city could copy.
- "what_happened": one or two sentences on what the item reports (who, what, when, scale, cost if given).
- "stage": one of {stages}.
- "topic": one of {topics}
- "public_safety": true/false.
- "theme": the single best-fit key from {themes}.
- "evaluation": how this pilot's results are being judged, one of {evaluation}. Use \
"none mentioned" unless the item says how results will be measured.
- "evaluation_note": one sentence: who is measuring what, and any early numbers the item \
reports. If nothing is said, write "The report does not say how results will be measured."
- "what_to_watch": one sentence naming the measurable outcome that would show whether it works.
- "research_status": one of {research}: what rigorous research (randomized or strong \
quasi-experimental) generally exists on this TYPE of idea, from your general knowledge. \
Do not name or cite specific studies.
- "research_note": one short phrase explaining the research_status.
- "novelty": integer 1-5 (5 = a genuinely new approach few places have tried).
- "novelty_note": short phrase why.
- "promise": integer 1-5 for how plausibly it could produce meaningful benefits at reasonable cost.
- "promise_note": short phrase why.
- "scalability": integer 1-5 (5 = could readily grow citywide or nationwide).
- "nyc_applicability": integer 1-5 (5 = New York City could adopt it directly).
- "nyc_note": short phrase why, including whether New York already does something similar.
- "confidence": "low"/"medium"/"high" given only a headline and summary.
""".replace("{stages}", json.dumps(STAGES)).replace("{evaluation}", json.dumps(EVALUATION)) \
   .replace("{research}", json.dumps(RESEARCH))


def call(key, it):
    body = {"model": MODEL, "max_tokens": 3000, "output_config": EFFORT,
            "messages": [{"role": "user", "content": PROMPT.format(
                title=it["title"], outlet=it["outlet"], published=it.get("published") or "unknown",
                summary=it.get("summary_raw") or "(none)", topics=TOPICS, themes=C.THEME_KEYS)}]}
    r = requests.post(API_URL, json=body, timeout=90, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    r.raise_for_status()
    data = r.json()
    text = re.sub(r"^```(json)?|```$", "", response_text(data), flags=re.M).strip()
    text = text[text.find("{"): text.rfind("}") + 1]
    return json.loads(text), data.get("usage", {})


def pick(v, allowed, default):
    v = (v or "").strip()
    return v if v in allowed else default


def compute_score(p):
    """0-100. Novelty and promise lead (the point is ideas worth watching), then
    New York readiness and scalability; a lift for public safety and for ideas
    research has not yet settled."""
    n = lambda k: max(1, min(5, int(p.get(k) or 1)))
    s = n("novelty") / 5 * 30 + n("promise") / 5 * 25 + n("nyc_applicability") / 5 * 20 \
        + n("scalability") / 5 * 15
    if p.get("public_safety"):
        s += 7
    if p.get("research_status") == "none known":
        s += 5
    if p.get("confidence") == "low":
        s -= 5
    return round(max(0, min(100, s)))


def record(it, s):
    def txt(k):
        return (s.get(k) or "").strip() if isinstance(s.get(k), str) else ""

    def num(k):
        try:
            return max(1, min(5, int(s.get(k) or 1)))
        except (TypeError, ValueError):
            return 1
    rec = dict(it)
    rec.update({
        "is_pilot": bool(s.get("is_pilot")),
        "program": txt("program"), "place": txt("place"), "country": txt("country"),
        "level": txt("level"), "idea": txt("idea"), "what_happened": txt("what_happened"),
        "stage": pick(s.get("stage"), STAGES, "launched"),
        "topic": txt("topic") or "other", "public_safety": bool(s.get("public_safety")),
        "theme": pick(s.get("theme"), C.THEME_KEYS, "other"),
        "evaluation": pick(s.get("evaluation"), EVALUATION, "none mentioned"),
        "evaluation_note": txt("evaluation_note"), "what_to_watch": txt("what_to_watch"),
        "research_status": pick(s.get("research_status"), RESEARCH, "early or mixed"),
        "research_note": txt("research_note"),
        "novelty": num("novelty"), "novelty_note": txt("novelty_note"),
        "promise": num("promise"), "promise_note": txt("promise_note"),
        "scalability": num("scalability"),
        "nyc_applicability": num("nyc_applicability"), "nyc_note": txt("nyc_note"),
        "confidence": pick(s.get("confidence"), ["low", "medium", "high"], "low"),
        "scored_at": time.strftime("%Y-%m-%d"),
    })
    rec["score"] = compute_score(rec)
    return rec


FAMILY_PROMPT = """Below is a numbered list of government programs from news coverage. \
Group programs that are the SAME core idea being tried in different places (for example, \
police drones sent ahead of officers to 911 calls in several cities). Only group items that \
a policy reader would call the same idea; do not group by broad topic.

Return ONLY a JSON object: {{"groups": [{{"label": "short plain-English name of the shared \
idea", "members": [item numbers]}}]}}. Include only groups with two or more members.

{lines}
"""


def families(cards):
    """One cheap call that groups the same idea tried in different places.
    Returns {card index: label}. On any failure, returns {} so publishing goes on."""
    if len(cards) < 2:
        return {}
    lines = "\n".join(f"{i}. {c.get('program')} ({c.get('place')}): {c.get('idea')}"
                      for i, c in enumerate(cards))
    try:
        body = {"model": MODEL, "max_tokens": 16000, "output_config": EFFORT,
                "messages": [{"role": "user", "content": FAMILY_PROMPT.format(lines=lines)}]}
        r = requests.post(API_URL, json=body, timeout=300, headers={
            "x-api-key": get_api_key(), "anthropic-version": "2023-06-01",
            "content-type": "application/json"})
        r.raise_for_status()
        text = response_text(r.json())
        text = text[text.find("{"): text.rfind("}") + 1]
        out = {}
        for g in json.loads(text).get("groups", []):
            m = [i for i in g.get("members", []) if isinstance(i, int) and 0 <= i < len(cards)]
            if len(m) >= 2 and g.get("label"):
                for i in m:
                    out.setdefault(i, g["label"].strip())
        return out
    except Exception as e:
        log(f"grouping skipped ({str(e)[:80]})")
        return {}


def publish(archive):
    """Pilots only, newest coverage kept; reports of the same program in the same
    place are folded into one card that lists every outlet."""
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
    groups = {}
    for p in archive.values():
        if not p.get("is_pilot"):
            continue
        for k in ("place", "country"):   # drop the model's asides, e.g. "(inferred from headline)"
            p[k] = re.sub(r"\s*\([^)]*\)", "", p.get(k) or "").strip() or "Unknown"
        k = norm(p.get("place")) + "|" + norm(p.get("program"))
        if k == "|":
            k = p["id"]
        groups.setdefault(k, []).append(p)
    out = []
    for g in groups.values():
        g.sort(key=lambda p: (p.get("score", 0), p.get("published") or ""), reverse=True)
        best = {k: v for k, v in g[0].items() if k not in ("summary_raw", "feed")}
        best["coverage"] = [{"outlet": p["outlet"], "url": p["url"], "title": p["title"],
                             "published": p.get("published")} for p in g]
        out.append(best)
    out.sort(key=lambda p: p.get("score", 0), reverse=True)

    # Fold the same idea tried in several places into its best card, listing the rest.
    fam = families(out)
    by_label = {}
    for i, label in fam.items():
        by_label.setdefault(label, []).append(i)
    drop = set()
    for label, idx in by_label.items():
        idx.sort(key=lambda i: out[i].get("score", 0), reverse=True)
        lead = out[idx[0]]
        lead["family"] = label
        # one entry per other place (the lead's own place folds into its coverage)
        seen_places = {norm(lead.get("place"))}
        lead["elsewhere"] = []
        for i in idx[1:]:
            pl = norm(out[i].get("place"))
            if pl in seen_places:
                if pl == norm(lead.get("place")):
                    lead["coverage"] += out[i]["coverage"]
                continue
            seen_places.add(pl)
            lead["elsewhere"].append({"place": out[i].get("place"), "program": out[i].get("program"),
                                      "stage": out[i].get("stage"), "url": out[i]["coverage"][0]["url"],
                                      "outlet": out[i]["coverage"][0]["outlet"],
                                      "published": out[i].get("published")})
        drop.update(idx[1:])
    out = [c for i, c in enumerate(out) if i not in drop]
    for c in out:
        c["tier"] = C.tier(c.get("score"), C.PILOT_TIERS)
    if by_label:
        log(f"grouped {len(drop) + len(by_label)} programs into {len(by_label)} shared ideas")
    if not out:
        sys.exit("ERROR: no pilots to publish; refusing to overwrite the site data")
    meta = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "count": len(out), "sources": SOURCE_SUMMARY,
            "themes": [{"key": k, "label": l, "blurb": b} for k, l, b in C.THEMES],
            "pilots": out}
    with open(SITE, "w") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))
    log(f"published {len(out)} pilots -> {SITE}")


def main():
    archive = {}
    if os.path.exists(ARCHIVE):
        with open(ARCHIVE) as f:
            archive = {p["id"]: p for p in json.load(f).get("items", [])}
    todo = [it for it in fetch() if it["id"] not in archive]
    log(f"{len(todo)} new items to read")
    key = get_api_key()
    itok = otok = err = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(call, key, it): it for it in todo}
        for fut in as_completed(futs):
            it = futs[fut]
            try:
                s, u = fut.result()
                itok += u.get("input_tokens", 0); otok += u.get("output_tokens", 0)
                archive[it["id"]] = record(it, s)
            except Exception as e:
                err += 1
                log(f"ERR {it['id']} {str(e)[:100]}")
    with open(ARCHIVE, "w") as f:
        json.dump({"items": list(archive.values())}, f, indent=1)
    publish(archive)
    cost = itok / 1e6 * 0.10 + otok / 1e6 * 0.50
    log(f"new={len(todo)} errors={err} archive={len(archive)} est_cost=${cost:.3f}")
    os.makedirs("logs", exist_ok=True)
    with open("logs/fetch_problems.txt", "a") as f:
        for p in PROBLEMS:
            f.write(f"\npilots {p}")
    if todo and err > len(todo) / 2:
        sys.exit("ERROR: most pilot reads failed")


if __name__ == "__main__":
    main()
