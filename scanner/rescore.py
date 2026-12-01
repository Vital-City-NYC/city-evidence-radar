"""
Recompute every score from the ratings already stored, then republish both views.

Use after changing a weight in score.compute_score (research findings) or
pilots.compute_score (new ideas being tried). It sends nothing to the model for
scoring; the only API call is the pilots view's one-shot grouping of the same idea
across places (a cent or two).

Usage: python3 -m scanner.rescore
"""
import json
import sys

sys.path.insert(0, ".")
from scanner import pilots as P
from scanner import publish as PUB
from scanner import score as S


def main():
    with open("data/papers.json") as f:
        data = json.load(f)
    changed = 0
    for p in data["papers"]:
        if "causal_strength" in p:
            new = S.compute_score(p)
            changed += new != p.get("score")
            p["score"] = new
    with open("data/papers.json", "w") as f:
        json.dump(data, f, indent=2)
    print(f"  [rescore] research: {changed} of {len(data['papers'])} scores changed")

    with open(P.ARCHIVE) as f:
        arch = json.load(f)
    changed = 0
    for p in arch["items"]:
        if p.get("is_pilot"):
            new = P.compute_score(p)
            changed += new != p.get("score")
            p["score"] = new
    with open(P.ARCHIVE, "w") as f:
        json.dump(arch, f, indent=1)
    print(f"  [rescore] pilots: {changed} scores changed")

    PUB.main()
    P.publish({p["id"]: p for p in arch["items"]})


if __name__ == "__main__":
    main()
