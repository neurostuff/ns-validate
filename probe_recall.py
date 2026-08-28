#!/usr/bin/env python3
"""Estimate the recall of the case-control query against what the row-group names say.

MKDAChi2 compares two sets of studies, so it needs the second set to be a clean complement
of the first. A precise-but-low-recall query breaks that: the contrasts it missed sit in the
comparison set, carrying the very signal the association map is testing for, and the
association is pulled toward zero. A collapse in the association map is therefore ambiguous
between "no spatial specificity" and "the comparison set is contaminated".

The reference here is the parsed row group's own NAME. It is weak -- a name is not a
classification, it is unavailable when the table has no informative caption, and this
matcher only sees the vocabulary listed below -- so treat the numbers as a floor on the
misses, not a measurement of truth. What it can establish is whether the comparison set
contains row groups that plainly announce themselves as case-control contrasts.
"""
from __future__ import annotations
import argparse, glob, json, re, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path("study-schema/review").resolve()))

PATIENT = r"(?:schizophreni\w*|schizoaffective|sz|scz|szp|ssd|fesz|fep|patients?|pts|probands?|psychotic|psychosis|cases?)"
CONTROL = r"(?:healthy(?:\s+\w+)?|controls?|hcs?|ncs?|hvs?|comparison\s+(?:subjects?|group)|normals?)"
#: `>` or an explicit word for it. `<` is excluded: it appears in p-value text far more
#: often than as a contrast operator ("controls>patients (p<0.001)").
GT = r"(?:>|greater\s+than|more\s+than|increased?\s+(?:in|relative)|higher\s+(?:in|than))"


def direction_from_name(name: str) -> str | None:
    """'patients > controls', 'controls > patients', or None if the name does not say."""

    text = f" {re.sub(r'[_/|]', ' ', str(name or '')).lower()} "
    text = re.sub(r"\(\s*p\s*[<>=].*?\)", " ", text)      # strip p-value parentheticals
    if re.search(rf"\b{PATIENT}\b[^>]{{0,40}}{GT}[^>]{{0,40}}\b{CONTROL}\b", text):
        return "patients > controls"
    if re.search(rf"\b{CONTROL}\b[^>]{{0,40}}{GT}[^>]{{0,40}}\b{PATIENT}\b", text):
        return "patients < controls"
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--texts", type=Path, default=Path("data/runs/schiz/texts"))
    ap.add_argument("--contrasts", type=Path,
                    default=Path("data/eval/sz_contrasts_v2.json"))
    ap.add_argument("--show", type=int, default=10)
    args = ap.parse_args()

    import parse_tables

    rows = json.loads(args.contrasts.read_text())
    captured = {(r["study"], r["key"]): r["relation"] for r in rows}

    named: dict[tuple[str, str], tuple[str, str, int]] = {}
    for path in sorted(glob.glob(str(args.texts / "*" / "stage1" / "analyses.json"))):
        study = Path(path).parent.parent.name
        parsed = json.loads(Path(path).read_text()).get("analyses") or []
        for key, entry in zip(parse_tables.parse_keys(parsed), parsed):
            said = direction_from_name(entry.get("name"))
            if said:
                foci = len(entry.get("points") or [])
                named[(study, key)] = (said, str(entry.get("name"))[:64], foci)

    print(f"{len(named)} row groups whose NAME states a case-control direction\n")
    tally = Counter()
    misses: list[tuple] = []
    for ident, (said, name, foci) in named.items():
        got = captured.get(ident)
        if got is None:
            tally[f"MISSED  ({said})"] += 1
            misses.append((ident, said, name, foci))
        elif got == said:
            tally[f"agreed  ({said})"] += 1
        else:
            tally[f"DISAGREED direction (name {said}, query {got})"] += 1
    for label, n in sorted(tally.items(), key=lambda kv: -kv[1]):
        print(f"  {n:4d}  {label}")

    agreed = sum(n for k, n in tally.items() if k.startswith("agreed"))
    print(f"\nrecall against the name reference: {agreed}/{len(named)} "
          f"= {agreed/max(1,len(named)):.1%}")

    # the number that decides whether chi2 was valid
    lt = [r for r in rows if r["relation"] == "patients < controls"]
    with_lt = {r["study"] for r in lt}
    set2_studies = {s for (s, _k) in named} - with_lt
    contaminating = [m for m in misses
                     if m[1] == "patients < controls" and m[0][0] not in with_lt]
    print(f"\ncontamination of the chi2 comparison set (Control > SZ, disjoint arm):")
    print(f"  studies with NO query-detected Control>SZ contrast whose row-group names "
          f"nonetheless state one: {len({m[0][0] for m in contaminating})}")
    print(f"  such row groups: {len(contaminating)}, carrying "
          f"{sum(m[3] for m in contaminating)} foci")

    print(f"\nsample of missed row groups:")
    for (study, key), said, name, foci in misses[:args.show]:
        print(f"  {study} {key:10s} {said:22s} {foci:3d} foci  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
