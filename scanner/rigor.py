"""
One-time backfill: give every relevant study a "rigor_note" (its single biggest
limitation, in plain English), its specific method ("method_type"), whether the
abstract reports pre-registration ("preregistered"), and a fuller method
description where the old one was missing. New studies get both from score.py's main prompt.

Reads abstracts from the archive (data/papers.json). Only relevant studies
without a rigor_note are sent, so re-running costs nothing once done.
Usage: python3 -m scanner.rigor
"""
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

sys.path.insert(0, ".")
from scanner.score import API_URL, EFFORT, MODEL, get_api_key, response_text

PROMPT = """You are an evidence analyst. From this study's title and abstract, judge its rigor.

TITLE: {title}
VENUE: {venue}
DESIGN LABEL (already assigned): {causal}
CURRENT METHOD NOTE: {method}
ABSTRACT: {abstract}

Return ONLY a JSON object with these keys:
- "method": one or two sentences on how the study was conducted: the design, what it was \
compared against (control group, comparison places, before/after), the data, the setting, \
the sample size and the follow-up period, as far as the abstract states them. If the \
abstract does not describe the method, return "Not described in abstract".
- "method_type": the study's main method, one of ["randomized controlled trial", "difference-in-differences", "regression discontinuity", \
"instrumental variables", "synthetic control", "event study or interrupted time series", \
"other natural experiment", "matching or propensity scores", "systematic review or meta-analysis", \
"regression with controls", "cost-benefit or simulation model", "qualitative", \
"descriptive or survey", "theory or commentary"].
- "preregistered": "yes" ONLY if the abstract explicitly says the study, trial or analysis \
plan was pre-registered or gives a trial registration number (e.g. AEARCTR-, NCT, ISRCTN, \
OSF registration). Otherwise "not mentioned". Beware look-alikes that are not study \
registration: voter preregistration, disease or trauma registries, census registration.
- "rigor_note": one plain-English sentence on the single biggest limitation or threat to \
the finding (e.g. "No comparison group, so the drop may reflect citywide trends", "Small \
sample of 40 people", "Outcomes are self-reported", "Only six months of follow-up"). If the \
abstract is too thin to judge rigor, say what is missing.
"""


def call(key, p):
    body = {"model": MODEL, "max_tokens": 2048, "output_config": EFFORT,
            "messages": [{"role": "user", "content": PROMPT.format(
                title=p["title"], venue=p.get("venue", ""), causal=p.get("causal_strength", ""),
                method=p.get("method", ""),
                abstract=(p.get("abstract") or "(no abstract available)")[:4000])}]}
    r = requests.post(API_URL, json=body, timeout=90, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    r.raise_for_status()
    data = r.json()
    text = re.sub(r"^```(json)?|```$", "", response_text(data), flags=re.M).strip()
    text = text[text.find("{"): text.rfind("}") + 1]
    return json.loads(text), data.get("usage", {})


def main():
    with open("data/papers.json") as f:
        data = json.load(f)
    todo = [p for p in data["papers"] if p.get("relevant")
            and not (p.get("rigor_note") and p.get("method_type"))]
    print(f"  [rigor] {len(todo)} relevant studies need rigor fields")
    key = get_api_key()
    itok = otok = done = err = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(call, key, p): p for p in todo}
        for fut in as_completed(futs):
            p = futs[fut]
            try:
                s, u = fut.result()
                itok += u.get("input_tokens", 0); otok += u.get("output_tokens", 0)
                if (s.get("rigor_note") or "").strip() and not p.get("rigor_note"):
                    p["rigor_note"] = s["rigor_note"].strip()
                p["method_type"] = (s.get("method_type") or "").strip()
                p["preregistered"] = "yes" if str(s.get("preregistered", "")).strip().lower() == "yes" else "not mentioned"
                old = (p.get("method") or "").strip()
                new = (s.get("method") or "").strip()
                if new and (len(old) < 40 or old.lower().startswith("not ")):
                    p["method"] = new
                done += 1
                if done % 100 == 0:
                    print(f"  [rigor] {done} done", flush=True)
            except Exception as e:
                err += 1
                print(f"  [rigor] ERR {p['id']} {str(e)[:100]}", flush=True)
    with open("data/papers.json", "w") as f:
        json.dump(data, f, indent=2)
    cost = itok / 1e6 * 0.10 + otok / 1e6 * 0.50
    print(f"  [rigor] done={done} errors={err} est_cost=${cost:.3f}")


if __name__ == "__main__":
    main()
