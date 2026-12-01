"""
Build the weekly digest of new high-scoring ideas.

iMessage delivery was retired (Josh turned iMessage notifications off). The
digest is printed to the run log, saved to logs/, and, on GitHub Actions,
written to the run's summary page so it is readable without opening the log.
"Recent" = scored within RECENT_DAYS. Only causal-evidence, relevant items
above the score threshold make the digest.
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, ".")
from scanner import config as C

SCORE_MIN = 60
STRONG = {"RCT", "strong quasi-experimental"}


def recent_winners():
    with open("data/papers.json") as f:
        papers = json.load(f).get("papers", [])
    cutoff = (datetime.now(timezone.utc) - timedelta(days=C.RECENT_DAYS)).strftime("%Y-%m-%d")
    picks = [p for p in papers
             if p.get("relevant")
             and p.get("causal_strength") in STRONG
             and p.get("score", 0) >= SCORE_MIN
             and (p.get("scored_at") or "") >= cutoff]
    picks.sort(key=lambda p: p.get("score", 0), reverse=True)
    return picks


def build_message(picks, site_url):
    if not picks:
        return None
    lines = [f"City Evidence Radar — {len(picks)} new vetted idea(s) this week:\n"]
    for p in picks[:8]:
        flag = "🚨 " if p.get("public_safety") else "• "
        lines.append(f"{flag}[{p.get('tier') or C.tier(p.get('score'), C.RESEARCH_TIERS)}] {p['title']}")
        if p.get("idea"):
            lines.append(f"   {p['idea']}")
        if p.get("effect_size"):
            lines.append(f"   Effect: {p['effect_size']} · Reached: {p.get('reach','n/a')}")
        lines.append(f"   {p['causal_strength']} · {p['source']} · {p['url']}\n")
    if len(picks) > 8:
        lines.append(f"…and {len(picks)-8} more.\n")
    if site_url:
        lines.append(f"Browse all: {site_url}")
    return "\n".join(lines)


def main():
    site_url = sys.argv[1] if len(sys.argv) > 1 else ""
    picks = recent_winners()
    msg = build_message(picks, site_url)
    if not msg:
        print("  [digest] no new winners this week")
        return
    os.makedirs("logs", exist_ok=True)
    # save a copy regardless
    with open(f"logs/digest_{time.strftime('%Y%m%d')}.txt", "w") as f:
        f.write(msg)
    print(f"  [digest] {len(picks)} new vetted idea(s):\n")
    print(msg)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write("## City Evidence Radar digest\n\n```\n" + msg + "\n```\n")


if __name__ == "__main__":
    main()
