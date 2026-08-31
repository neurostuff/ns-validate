"""Flag the extraction mistakes that a validator cannot see.

`validate_record.py` answers "is this a legal record?". Every check here answers
"is this record about the paper it was extracted from?", which is a different question
and the one adjudication keeps turning up. Each check was written after finding the
mistake by hand in a real record, so the list is empirical rather than imagined.

Findings are suspicions, not errors: a flag means look, not fix. Run before reading a
paper and it tells you where to look first.

    python audit_records.py            # every record in data/records
    python audit_records.py --paper TgcHKMRfrVog
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RECORDS = ROOT / "data" / "records"
TEXTS = ROOT / "data" / "texts"


def value(node):
    if isinstance(node, dict) and "extraction_status" in node:
        return node.get("value") if node["extraction_status"] == "extracted" else None
    return node


def walk_terms(record) -> dict[str, str]:
    """`term local_id -> owning model_estimation local_id`."""

    owner = {}
    for model in record.get("model_estimations") or []:
        for term in model.get("terms") or []:
            if isinstance(term, dict) and term.get("local_id"):
                owner[term["local_id"]] = model.get("local_id")
    return owner


def audit(paper: str) -> list[str]:
    record = json.loads((RECORDS / f"{paper}.extraction.json").read_text("utf-8"))
    text_path = TEXTS / paper / "processed" / "local" / "text.tables.txt"
    text = text_path.read_text("utf-8") if text_path.is_file() else ""
    found: list[str] = []

    # 1. A stated coordinate space left unreported. The space is the one thing every
    #    downstream meta-analysis needs and it is almost never in the results table.
    stated = sorted({m.upper() for m in re.findall(r"\bMNI\b|\bTalairach\b|\bTal\b",
                                                   text, re.I)})
    for index, analysis in enumerate(record.get("analyses") or []):
        if stated and value(analysis.get("coordinate_space")) is None:
            found.append(f"analyses[{index}].coordinate_space unreported, "
                         f"but the paper says {'/'.join(stated)}")

    # 2. One cohort's demographics copied onto every cohort. Two groups sharing an
    #    age mean to the decimal is nearly always the whole-sample row, and it turns
    #    one cohort into N cohorts for anyone pooling.
    ages = defaultdict(list)
    for index, group in enumerate(record.get("groups") or []):
        mean = value(group.get("age_mean"))
        if mean is not None:
            ages[mean].append(index)
    for mean, indices in ages.items():
        if len(indices) > 1:
            found.append(f"groups {indices} all report age_mean={mean} -- "
                         "whole-sample demographics copied onto subgroups?")

    # 3. A cell naming a term from a different model than the analysis declares. The
    #    validator resolves local_ids globally, so this is invisible to it.
    #    A model's `inputs_from` chain counts as its own: a second-level one-sample
    #    t-test asks whether a *first-level* regressor's coefficient differs from zero,
    #    so naming that first-level term is the correct description of the effect, not a
    #    stray reference. Only an unwired jump between models is worth a look.
    owner = walk_terms(record)
    upstream = {m.get("local_id"): set(m.get("inputs_from") or [])
                for m in record.get("model_estimations") or []}

    def reachable(start: str | None) -> set[str]:
        seen, todo = set(), [start] if start else []
        while todo:
            current = todo.pop()
            if current in seen:
                continue
            seen.add(current)
            todo.extend(upstream.get(current) or ())
        return seen

    for index, analysis in enumerate(record.get("analyses") or []):
        declared = analysis.get("model_estimation")
        allowed = reachable(declared)
        for cell in (analysis.get("effect") or {}).get("cells") or []:
            term = cell.get("term")
            if term and owner.get(term) and declared and owner[term] not in allowed:
                found.append(f"analyses[{index}] declares {declared} but its cell uses "
                             f"{term}, which belongs to {owner[term]} — and that model "
                             "is not upstream of the declared one")

    # 4. An analysed N larger than the cohort it came from.
    sizes = {g.get("local_id"): value(g.get("acquired_count")) or value(g.get("enrolled_count"))
             for g in record.get("groups") or []}
    for index, analysis in enumerate(record.get("analyses") or []):
        for entry in analysis.get("groups") or []:
            n, size = value(entry.get("n")), sizes.get(entry.get("group"))
            if n and size and n > size:
                found.append(f"analyses[{index}] analyses n={n} of "
                             f"{entry.get('group')}, which has only {size}")

    # 5. Thresholding described in the paper but absent from the record.
    schemes = {s.get("local_id"): s for s in record.get("inference_settings") or []}
    for index, analysis in enumerate(record.get("analyses") or []):
        settings = schemes.get(analysis.get("inference_settings")) or {}
        filled = sum(1 for v in settings.values() if value(v) is not None)
        if filled <= 1 and re.search(r"FWE|FDR|cluster|permutation|TFCE", text, re.I):
            found.append(f"analyses[{index}].inference_settings almost empty "
                         f"({filled} filled) though the paper describes thresholding")

    # 6. Field strength stated and not recorded.
    tesla = re.search(r"(\d(?:\.\d)?)\s*[- ]?\s*(?:T\b|Tesla)", text)
    for index, acquisition in enumerate(record.get("acquisitions") or []):
        if tesla and value(acquisition.get("modality")) in ("fMRI", "sMRI", "dMRI", "MRI"):
            if value(acquisition.get("magnetic_field_strength_tesla")) is None:
                found.append(f"acquisitions[{index}] has no field strength though the "
                             f"paper says {tesla.group(1)}T")

    # 7. A group that no analysis analyses, and an analysis with no group.
    used = {e.get("group") for a in record.get("analyses") or []
            for e in a.get("groups") or []}
    for group in record.get("groups") or []:
        if group.get("local_id") not in used:
            found.append(f"group {group.get('local_id')} is analysed by nothing")
    for index, analysis in enumerate(record.get("analyses") or []):
        if not (analysis.get("groups") or []):
            found.append(f"analyses[{index}] names no group")

    # 9. A contrast that cannot say which way it went. Cell.direction is where the sign
    #    of an effect lives and the only place it lives, so an effect whose every cell
    #    is unsigned records that something differed and not what. All three unsigned
    #    values count: they differ in why there is no sign, not in whether there is one.
    for index, analysis in enumerate(record.get("analyses") or []):
        cells = (analysis.get("effect") or {}).get("cells") or []
        directions = {value(c.get("direction")) for c in cells}
        if len(cells) > 1 and directions <= {"unstated", "undirected", "held", None}:
            found.append(f"analyses[{index}] has {len(cells)} cells and no signed "
                         "direction on any of them")

    # 10. A cohort called healthy that carries a diagnosis.
    for index, group in enumerate(record.get("groups") or []):
        conditions = value(group.get("medical_condition")) or []
        if value(group.get("is_healthy")) is True and conditions:
            found.append(f"groups[{index}] is_healthy=true but medical_condition="
                         f"{conditions}")

    # 11. Foci of both signs inside one analysis. Cell.direction is one value for the
    #     whole effect, so an analysis whose table row-group mixes a positive and a
    #     negative statistic cannot be signed at all -- whichever direction it takes is
    #     wrong for some of its own coordinates. Read off stage 1, which parses the
    #     statistic with its sign, and only for families where a sign means something:
    #     chi-square and F are non-negative by construction and carry no direction.
    stage1 = TEXTS / paper / "stage1" / "analyses.json"
    signed_kinds = {"t-statistic", "z-statistic", "correlation", "beta"}
    if stage1.is_file():
        by_name = {value(a.get("name")): a for a in record.get("analyses") or []}
        for parsed in json.loads(stage1.read_text("utf-8")).get("analyses") or []:
            signs = set()
            for point in parsed.get("points") or []:
                for entry in point.get("values") or []:
                    if entry.get("kind") in signed_kinds and isinstance(
                            entry.get("value"), (int, float)):
                        signs.add(entry["value"] < 0)
            if len(signs) > 1:
                analysis = by_name.get(parsed.get("name"))
                claimed = [value(c.get("direction"))
                           for c in ((analysis or {}).get("effect") or {}).get("cells") or []]
                found.append(
                    f"'{parsed.get('name')}' has foci of both signs but the record signs "
                    f"it {claimed or '[none]'} -- one analysis, two directions, so this "
                    "row-group needs splitting")

    # 12. Two independent reads of the same table disagreeing about the statistic.
    #     The extraction reads the caption and stage 1 reads the column header, and a
    #     paper can say different things in the two: "two-sample T-test" over a column
    #     headed "Peak Voxel (Z)". They agree 48 times in 50 here, so a disagreement is
    #     worth a look rather than noise.
    if stage1.is_file():
        kinds = {"t-statistic": "t", "z-statistic": "z", "f-statistic": "f",
                 "correlation": "correlation", "beta": "beta"}
        table_map = TEXTS / paper / "stage1" / "table-map.json"
        mapping = json.loads(table_map.read_text("utf-8")) if table_map.is_file() else {}
        by_table: dict[str, set[str]] = {}
        for parsed in json.loads(stage1.read_text("utf-8")).get("analyses") or []:
            local = mapping.get(parsed.get("table_id"))
            for point in parsed.get("points") or []:
                for entry in point.get("values") or []:
                    if entry.get("kind") in kinds:
                        by_table.setdefault(local, set()).add(kinds[entry["kind"]])
        for index, analysis in enumerate(record.get("analyses") or []):
            family = value(((analysis.get("effect") or {}).get("statistic") or {})
                           .get("family"))
            seen = set().union(*(by_table.get(t, set())
                                 for t in analysis.get("tables") or [])) if \
                analysis.get("tables") else set()
            if family and len(seen) == 1 and family not in seen:
                found.append(f"analyses[{index}] records statistic family "
                             f"'{family}' but the table's own values are "
                             f"'{seen.pop()}'")

    # 8. An arm nothing reaches. Both routes count: the schema puts the arm on a Group
    #    in a parallel design and on a FactorLevel in a crossover ("the arm is a
    #    property of a Condition here, not of a Group"), so checking only Group.arm
    #    flags every correctly-modelled crossover.
    armed = {value(g.get("arm")) or g.get("arm") for g in record.get("groups") or []}
    for model in record.get("model_estimations") or []:
        for term in model.get("terms") or []:
            for level in (term.get("levels") or []) if isinstance(term, dict) else []:
                armed |= set(level.get("arms") or [])
    for arm in (record.get("design") or {}).get("arms") or []:
        if arm.get("local_id") not in armed:
            found.append(f"arm {arm.get('local_id')} is reached by no group and no "
                         "factor level")

    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--paper")
    args = parser.parse_args()

    papers = ([args.paper] if args.paper
              else sorted(p.name.split(".")[0] for p in RECORDS.glob("*.extraction.json")))
    total = 0
    for paper in papers:
        findings = audit(paper)
        total += len(findings)
        print(f"\n=== {paper}: {len(findings)} to look at")
        for line in findings:
            print(f"  - {line}")
    print(f"\n{total} across {len(papers)} record(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
