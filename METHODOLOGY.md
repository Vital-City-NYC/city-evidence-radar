# City Evidence Radar — Methodology

A standing scanner that vets new research — working papers, conference/preprints, and
journal articles — for **scalable, cost-effective ideas to improve city life, with an
emphasis on public safety**. This document records every
source, filter, and calculation.

## What it does, end to end

1. **Fetch** the newest items from each source (see below).
2. **Gate** the noisiest broad feeds with a keyword filter so off-topic papers never
   reach the paid scoring step.
3. **Score** every unseen item with Claude (Haiku) reading the **title + abstract only**.
4. **Rank** with a transparent 0–100 formula, shown on the site as four tiers.
5. **Publish** to the web app and **write a weekly digest** of new high-scorers to the run summary.

Already-scored items are cached by ID, so each weekly run only scores new
papers. That keeps the recurring API cost to pennies.

## Sources (all free, no-key APIs/feeds)

| Source | What | How fetched |
|---|---|---|
| **NBER** | New economics working papers | `back.nber.org/rss/new.xml` |
| **arXiv** | Preprints in `econ.GN`, `cs.CY`, `stat.AP` | arXiv API, newest 120 |
| **28 peer-reviewed journals** | Criminology, urban economics, policy, housing, transit, health and education (see `scanner/config.py`) | Crossref API by ISSN, newest 12 each |
| **Campbell Collaboration** | Systematic reviews of social and justice interventions | Wiley RSS |
| **World Bank** | Policy research working papers | Documents and Reports API, newest 60 |
| **SocArXiv** | Open social-science preprints | OSF API, newest 50 |
| **Urban Institute** | Applied urban-policy research | `urban.org/research/rss.xml` |
| **J-PAL** | Randomized-evaluation lab | `povertyactionlab.org/rss.xml` |

### Journals indexed
Criminology and public safety: Journal of Quantitative Criminology · Journal of
Experimental Criminology · Criminology · Criminology & Public Policy · Justice Quarterly ·
Journal of Research in Crime and Delinquency · Criminal Justice and Behavior · Police
Quarterly · Journal of Criminal Justice · Injury Prevention.
Urban, policy and economics: Journal of Urban Economics · Urban Affairs Review · Journal
of Urban Affairs · Journal of Policy Analysis and Management · Regional Science and Urban
Economics · Journal of Public Economics · American Economic Journal: Applied Economics ·
American Economic Journal: Economic Policy · Journal of Human Resources.
Housing and transit: Housing Policy Debate · Housing Studies · Transportation Research
Part A.
Health: Journal of Urban Health · American Journal of Public Health · American Journal of
Preventive Medicine · Prevention Science · Health Affairs.
Education: Educational Evaluation and Policy Analysis.

### Known gaps
- **SSRN** has no open feed or API; its crime and economics work largely resurfaces via
  NBER, Crossref and SocArXiv, but coverage is not guaranteed.
- **IZA** discussion papers and the **Cochrane Library** were tested but their feeds
  returned nothing on the last probe.
- **Brookings, MDRC, RAND, Vera Institute, Manhattan Institute and Arnold Ventures** —
  their feeds 404 or block automated access as of the last probe and are not indexed.

## The seven scoring dimensions

Claude reads each abstract and returns structured judgments. These are **AI estimates
from the abstract only**, not from the full paper.

- **Causal strength** — `RCT` / `strong quasi-experimental` / `observational` /
  `descriptive` / `non-empirical`. A rigorous systematic review or meta-analysis of
  experiments counts as strong quasi-experimental. The web app defaults to showing only
  the top two tiers ("causal evidence only").
- **Effect magnitude** (1–5) — how large and robust the demonstrated effect is. A null or
  statistically insignificant result scores 1–2, so a rigorously evaluated study that found
  nothing ranks below one that moved the needle. This is the single heaviest factor.
- **Scalability** (1–5) — how readily the idea scales city- or nationwide.
- **Cost-effectiveness** (1–5) — cheapness per person helped; per-unit costs noted when
  the abstract states them.
- **NYC applicability** (1–5) — how directly NYC could implement it given its agencies
  and existing programs.
- **Underused** (1–5) — the gap between how strong the evidence is and how little the idea
  is deployed or funded in big US cities. Mainstream interventions (hot-spot
  policing, focused deterrence, body cameras) score low; well-evidenced but neglected ideas
  score high.
- **Novelty** (1–5) — how fresh or counterintuitive the framing is for public-safety or
  urban policy.
- **Theme** — the single best-fit editorial bundle (see below), used for the "group by
  theme" view.

It also tags **topic**, a **public-safety** flag, a one-sentence **idea**, a 2–3 sentence
**summary**, a one-sentence **method** note, and its own **confidence** (low/med/high).

For every paper it also extracts two scannable facts, shown on each card:
- **Size of effect** — the magnitude and direction of the study's main finding as the
  abstract reports it (e.g. "15% fewer parole violations", "0.18 SD higher test scores",
  "no significant effect"). Marked "Not quantified in abstract" when none is given.
- **People reached** — how many people/units the study covered (e.g. "1,156 parolees",
  "~30,000 court cases", "12 cities over 6 years"). Marked "Not stated in abstract" when
  the abstract omits it. This is the study's sample/scope, not a projection of how many a
  city-wide rollout would reach.

## The overall score (0–100), shown as a tier

Balanced weighting: effect size and rigor dominate; feasibility matters; underuse and
novelty are meaningful but secondary.

```
score  = effect_magnitude / 5 * 26      # up to 26 — the heaviest factor
       + causal_bonus                   # up to 20
       + scalability      / 5 * 13      # up to 13
       + cost             / 5 * 13      # up to 13
       + nyc_applicability/ 5 * 12      # up to 12
       + underused        / 5 * 9       # up to 9
       + novelty          / 5 * 7       # up to 7
       + 8   if public_safety           # public-safety emphasis
       - 5   if AI confidence is "low"
clamped to 0–100
```

`causal_bonus`: RCT 20 · strong quasi-experimental 14 · observational 6 · descriptive 1 ·
non-empirical 0.

The weights encode Josh's priorities: effect size first (so rigorously evaluated nulls
sink), then rigor and feasibility, then a secondary lift for underused and novel ideas,
with a small public-safety emphasis. They are deliberately simple and visible — adjust
them in `scanner/score.py` (`compute_score`).

### Tiers, not numbers

The site never shows the 0–100 number. An AI rating of an abstract cannot honestly tell
a 71 from a 74, so a precise score would suggest precision that isn't there. Each item
gets one of four tiers instead, and the number is used only to order items within a tier.
The 1–5 ratings on each card show as words (very low, low, moderate, high, very high).

| Tier | Research score | Pilot score | Share of research (Dec. 2026) | Share of pilots |
|---|---|---|---|---|
| Standout | 75 and up | 55 and up | 12% | 7% |
| Strong | 60–74 | 47–54 | 31% | 27% |
| Moderate | 45–59 | 40–46 | 39% | 43% |
| Limited | below 45 | below 40 | 19% | 23% |

Pilot scores run lower, because few untested programs earn high promise ratings, so their
cutoffs are lower too. The cutoffs live in `scanner/config.py` (`RESEARCH_TIERS`,
`PILOT_TIERS`); `publish.py` and `pilots.py` stamp each item's `tier`. The weekly digest
lists studies rated strong or standout (score 60 and up).

"Promising but underused" (a filter chip and a count at the top of the page) means a
study rated 4 or 5 on underused and at least 3 on effect size.

## Editorial themes

Every idea is assigned one best-fit theme. The list seeds Josh's bundles — alcohol and
addiction, reentry and reemployment, lead and environmental exposure, domestic violence,
schools and the school-to-prison pipeline — plus emergent ones (gun and community violence
intervention, behavioral and cognitive programs, place and the built environment, policing
and courts, housing, health and overdose response, youth and family, economic security).
The "group by theme" view bundles ideas under each theme with a short narrative framing,
so they read as policy directions rather than isolated studies. Themes live in
`scanner/config.py` (`THEMES`).

## Limitations

- Scores come from **abstracts, not full papers** — they can misjudge design, cost, or
  relevance. Always read the linked study before citing or acting.
- The causal-strength label is a heuristic; borderline designs may be mis-tiered.
- Real-world cost and scalability depend heavily on local context the abstract omits.
- Coverage is partial (see gaps above); absence from the radar is not evidence of absence.

## Cost

The only paid component is Claude scoring (Haiku 4.5, ~$1/$5 per million input/output
tokens). The one-time backfill of the initial archive cost well under $1; weekly runs
score only new items and cost pennies. Every run logs its token use and estimated cost.

## Files

- `scanner/config.py` — sources, journal ISSNs, thresholds
- `scanner/fetch.py` — resilient fetchers (one dead source never aborts the run)
- `scanner/score.py` — keyword gate + Claude scoring + score formula
- `scanner/digest.py` — weekly digest (run log and GitHub Actions summary)
- `scanner/publish.py` — builds the site file: relevant papers only, abstracts dropped, duplicates folded
- `run.sh` — orchestrator (fetch → score → publish → push → digest)
- `site/` — the web app (reads `papers.json`)
- `data/papers.json` — the scored archive (source of truth)


## Methodology and rigor on every study card

Each study card carries a "Methodology and rigor" panel:

- **Peer review** (`peer_review`, set in `scanner/publish.py` from the source, not by AI):
  journal articles and Campbell systematic reviews are peer reviewed; NBER and World Bank
  working papers, arXiv and SocArXiv preprints and Urban Institute reports are not (yet);
  J-PAL summaries are marked "check the source".
- **Method** (`method_type`, AI): the specific technique, from a fixed list (randomized
  controlled trial, difference-in-differences, regression discontinuity, instrumental
  variables, synthetic control, event study or interrupted time series, other natural
  experiment, matching, systematic review or meta-analysis, regression with controls,
  cost-benefit or simulation model, qualitative, descriptive or survey, theory), shown
  with the evidence tier and what that tier can prove.
- **Pre-registered** (`preregistered`, AI): "yes" only when the abstract explicitly
  reports a pre-registered design or a trial registration number. Otherwise "not
  mentioned", which does not mean the study was not registered. A keyword search was
  rejected because it matched trauma registries, census registration and voter
  preregistration.
- **How it was done:** comparison, data, setting, sample size and follow-up, as far as
  the abstract says.
- **Main weakness** (`rigor_note`, AI): the single biggest threat to the finding.
- **Confidence:** the model's own confidence in its read.

The page has "Peer reviewed only" and "Pre-registered only" filters. `scanner/rigor.py` backfilled the weakness note, method type, pre-registration flag and
fuller method descriptions for studies scored before this panel existed. New studies get both
from the main scoring prompt.

## New ideas being tried (`scanner/pilots.py`, `docs/pilots.html`)

A second stream tracks programs that governments are piloting or launching, especially
ones research has not yet tested.

- **Sources:** Google News searches for pilot and launch language (United States and
  United Kingdom editions, last seven days each run) plus the open feeds of Route Fifty,
  Smart Cities Dive, Cities Today, Reasons to be Cheerful, The Trace, Stateline, the
  National League of Cities, the OECD Observatory of Public Sector Innovation, Eurocities,
  Shelterforce, The Marshall Project, Streetsblog USA, Results for America, The 74 and
  Chalkbeat. Bloomberg Cities, Harvard's Data-Smart City Solutions, Governing, GovTech,
  Next City, Apolitical, Pew and the Council on Criminal Justice block automated access
  or publish no feed.
- **Reading:** Claude Haiku reads each headline and feed summary (not the full article),
  keeps only items reporting a specific program a government body or partner has
  launched, is piloting, approved or is expanding, and records the place, stage, how
  results are being measured, the outcome that would show it works, what research exists
  on this kind of idea (general judgment, never naming studies) and four 1-5 ratings.
- **Score (0-100):** novelty 30 + promise 25 + New York City readiness 20 + scalability 15,
  plus 7 for public safety and 5 when no research is known, minus 5 for low confidence.
- **Folding:** reports of the same program in the same place become one card listing
  every outlet.
- **Cost:** a 30-day seed of about 840 items cost well under a dollar; weekly runs read
  only new items.
