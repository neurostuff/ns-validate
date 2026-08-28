#!/usr/bin/env python3
"""How many ns-pond papers run the monetary incentive delay task, and do their parsed row
groups distinguish the anticipation and outcome phases?

The phase split is the point. A MID paper reports both phases from one sample, usually in
one table, and the anticipation/outcome dissociation -- ventral striatum at anticipation,
OFC/vmPFC at outcome -- exists only if those row groups are kept apart. Pool the table and
the two collapse into a generic reward network.

So this counts two different things, and the gap between them is the finding: how many
papers RUN the task, and how many have a parse whose row group names or table captions
already carry the phase. The second number is the ceiling on what a phase-aware
meta-analysis could select without re-reading the papers.
"""
from __future__ import annotations
import collections
import json
import re
from pathlib import Path

ROOT = Path("/data/alejandro/projects/ns-pond/data")

MID = re.compile(r"monetary incentive delay|\bMID task\b", re.I)
#: Phase vocabulary. Deliberately generous on the anticipation side -- "cue" is how many
#: papers name that phase -- and restricted to words that mean the delivered outcome on
#: the other, so "reward" alone (which names the task, not a phase) matches neither.
ANTIC = re.compile(r"anticipat|\bcue[sd]?\b|cue[- ]phase", re.I)
OUTCOME = re.compile(r"outcome|feedback|receipt|consummator|deliver|notification", re.I)

TEXTS = ("local/text.tables.txt", "pubget/text.txt", "ace/text.txt", "elsevier/text.txt")
PARSES = ("pubget", "ace", "elsevier")


def text_of(directory: Path) -> str:
    for relative in TEXTS:
        candidate = directory / "processed" / relative
        if candidate.is_file():
            try:
                return candidate.read_text(errors="ignore")
            except OSError:
                return ""
    return ""


def analyses_of(directory: Path) -> list[dict]:
    for flavour in PARSES:
        candidate = directory / "processed" / flavour / "analyses.jsonl"
        if not candidate.is_file():
            continue
        found = []
        for line in candidate.read_text(errors="ignore").splitlines():
            if line.strip():
                try:
                    found.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return found
    return []


def main() -> int:
    papers = sorted(p.name for p in ROOT.iterdir() if p.is_dir())
    print(f"{len(papers)} papers in the pond", flush=True)

    tally = collections.Counter()
    keep: dict[str, dict] = {}
    for name in papers:
        directory = ROOT / name
        body = text_of(directory)
        if not body or not MID.search(body):
            continue
        tally["papers running the MID task"] += 1

        analyses = analyses_of(directory)
        if not analyses:
            tally["  no parsed analyses at all"] += 1
            continue

        anticipation = outcome = both_in_one = foci = 0
        tables = set()
        for analysis in analyses:
            blob = " ".join(str(analysis.get(k) or "")
                            for k in ("name", "description", "table_caption"))
            hit_a, hit_o = bool(ANTIC.search(blob)), bool(OUTCOME.search(blob))
            anticipation += hit_a
            outcome += hit_o
            both_in_one += hit_a and hit_o
            if hit_a or hit_o:
                foci += len(analysis.get("coordinates") or [])
                tables.add(analysis.get("table_id"))

        tally["  with a parse"] += 1
        if anticipation and outcome:
            tally["papers whose parse names BOTH phases"] += 1
            keep[name] = {"anticipation": anticipation, "outcome": outcome,
                          "ambiguous": both_in_one, "foci": foci,
                          "tables": len(tables), "groups": len(analyses)}
            if len(tables) == 1:
                tally["    and both phases sit in ONE table"] += 1
        elif anticipation:
            tally["papers naming anticipation only"] += 1
        elif outcome:
            tally["papers naming outcome only"] += 1
        else:
            tally["papers whose parse names neither phase"] += 1

    for label, n in tally.most_common():
        print(f"  {n:5d}  {label}")

    if keep:
        rows = sorted(keep.items(), key=lambda kv: -kv[1]["foci"])
        print(f"\nboth-phase papers: {len(keep)}, "
              f"{sum(v['foci'] for v in keep.values())} foci in phase-named row groups")
        print(f"\n{'paper':16s} {'antic':>6s} {'outcome':>8s} {'ambig':>6s} "
              f"{'tables':>7s} {'groups':>7s} {'foci':>6s}")
        for name, v in rows[:15]:
            print(f"{name:16s} {v['anticipation']:6d} {v['outcome']:8d} "
                  f"{v['ambiguous']:6d} {v['tables']:7d} {v['groups']:7d} {v['foci']:6d}")
        Path("/tmp/w/mid_papers.json").write_text(json.dumps(keep, indent=1))
        print("\nwrote /tmp/w/mid_papers.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
