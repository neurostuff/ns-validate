#!/usr/bin/env python3
"""Pull reviewer contrast answers out of Label Studio into a direction table.

The gold artefact is a table of human judgements keyed by (analysis, term, level), not a
gold record. Nothing else from the record the reviewer was shown is treated as truth --
see docs/contrast-direction-rubric.md for why that boundary is where it is.

    python build_direction_gold.py --out data/gold/direction

Answers are kept per annotator rather than collapsed. Where two reviewers saw the same
cell their agreement is the only estimate of the ceiling this benchmark can be measured
against, and averaging it away at write time destroys it irrecoverably.

Each answer also records whether the reviewer *moved* the radio. The contrast task arrives
with every direction pre-selected from the extractor's prediction, so an untouched answer
is ambiguous between agreement and inattention -- 610 of 719 live answers are the
prediction verbatim. Reading those as gold would score an extractor against its own output.
The provenance tier is what keeps the two apart; see docs/contrast-direction-rubric.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lsapi  # noqa: E402

ROW = re.compile(r"^contrast_row_(\d+)_(\d+)$")

#: Provenance of a reviewer answer, strongest first.
#: `changed`   -- moved off the prediction: unambiguously a human judgement.
#: `accepted`  -- left on the prediction, but the reviewer affirmatively ticked `accept`
#:                for the analysis, which is a positive claim and not mere silence.
#: `unflagged` -- left on the prediction on an analysis the reviewer *did* flag, but for
#:                something other than its direction: `cells_wrong` is a complaint about
#:                which cells exist and `upstream_wrong` about the analysis existing at
#:                all. A reviewer who itemised what was wrong and did not name the
#:                direction engaged with the row without disputing its sign.
#: `silent`    -- left on the prediction where the direction itself was doubted
#:                (`direction_wrong`, `uncertain`) or no verdict was recorded. Excluded:
#:                164 of these sit on analyses ticked "right terms, wrong sides", where
#:                the untouched radio is the sign the reviewer just rejected.
TIERS = ("changed", "accepted", "unflagged", "silent")

#: Verdicts that put the direction of this analysis in doubt, so an untouched radio under
#: them cannot be read as endorsement of its sign.
DIRECTION_DOUBTED = {"direction_wrong", "uncertain"}

#: `unstated` was deleted from every vocabulary in favour of `not_reported` as the single
#: encoding of silence. Live answers predating that rename are read as what they meant.
VOCAB_ALIAS = {"unstated": "not_reported"}

SIGNED = {"positive", "negative"}


def collect(client: lsapi.Client, project: str = "ns-review-contrast",
            history: Mapping[str, str] | None = None) -> dict:
    found = client.projects().get(project)
    if found is None:
        raise SystemExit(f"no project {project!r} on {client.base_url}")

    papers: dict[str, dict] = defaultdict(lambda: {"cells": {}, "analyses": {}})
    stats = Counter()

    for task in client.iter_tasks(found["id"], detail=True):
        data = task.get("data") or {}
        if data.get("task_kind") != "contrast":
            continue
        annotations = task.get("annotations") or []
        if not annotations:
            stats["task_unreviewed"] += 1
            continue

        key = data.get("review_key") or ""
        parts = key.split("|")
        if len(parts) != 3:
            stats["task_unkeyed"] += 1
            continue
        paper, _, analysis = parts
        rows = data.get("rows") or []
        stats["task_reviewed"] += 1

        # The tier of an answer is what the reviewer *did* with the value in front of them,
        # so it has to be judged against the prediction they actually saw. Re-exporting the
        # tasks overwrites that, and after a sync the live prediction is no longer evidence
        # about a review taken before it. `--prediction-history` supplies the values as they
        # stood; without it a rebuild after an export silently reclassifies every answer.
        predictions: dict[str, str] = {}
        for pred in task.get("predictions") or []:
            for result in pred.get("result") or []:
                if ROW.match(result.get("from_name") or ""):
                    choices = (result.get("value") or {}).get("choices") or []
                    if choices:
                        predictions[result["from_name"]] = choices[0]
        if history is not None:
            key_prefix = f"{task.get('id')}|"
            recovered = {name.split("|", 1)[1]: value
                         for name, value in history.items()
                         if name.startswith(key_prefix)}
            if recovered:
                predictions = recovered
                stats["task_history_applied"] += 1

        entry = papers[paper]
        entry["analyses"].setdefault(analysis, {"verdicts": []})

        for ann in annotations:
            who = ann.get("completed_by")
            verdict: list[str] = []
            answers: dict[int, str] = {}
            for result in ann.get("result") or []:
                name = result.get("from_name") or ""
                choices = (result.get("value") or {}).get("choices") or []
                if not choices:
                    continue
                if name.startswith("contrast_verdict_"):
                    verdict = list(choices)
                    continue
                m = ROW.match(name)
                if m:
                    answers[int(m.group(2))] = (choices[0], name)

            if verdict:
                entry["analyses"][analysis]["verdicts"].append(
                    {"annotator": who, "verdict": verdict})

            for j, (raw, control) in answers.items():
                if j >= len(rows):
                    # The task was repatched with fewer rows after this answer was given;
                    # the row it addressed no longer exists, so the judgement has no cell.
                    stats["answer_orphaned"] += 1
                    continue
                row = rows[j]
                term, level = row.get("term"), row.get("level")
                if not term:
                    stats["answer_untermed"] += 1
                    continue
                direction = VOCAB_ALIAS.get(raw, raw)
                if raw in VOCAB_ALIAS:
                    stats["answer_vocab_aliased"] += 1
                if predictions.get(control) != raw:
                    tier = "changed"
                elif "accept" in verdict:
                    tier = "accepted"
                elif verdict and not (DIRECTION_DOUBTED & set(verdict)):
                    tier = "unflagged"
                else:
                    tier = "silent"
                stats[f"answer_{tier}"] += 1
                cell_key = f"{analysis}|{term}|{level or ''}"
                cell = entry["cells"].setdefault(cell_key, {
                    "analysis": analysis, "term": term, "level": level,
                    "label": row.get("label"), "answers": [],
                })
                cell["answers"].append({"annotator": who, "direction": direction,
                                        "tier": tier,
                                        "predicted": predictions.get(control)})
                stats["answer_kept"] += 1

    return {"papers": dict(papers), "stats": dict(stats)}


def freeze_predictions(client: lsapi.Client,
                       project: str = "ns-review-contrast") -> dict[str, str]:
    """Every contrast row's current pre-fill, keyed `<task id>|<control>`.

    Keyed on the task id rather than the review key because a task can be re-addressed by a
    re-extraction while its annotations stay put, and it is the annotation's pre-fill that
    is being preserved.
    """

    found = client.projects().get(project)
    if found is None:
        raise SystemExit(f"no project {project!r} on {client.base_url}")
    out: dict[str, str] = {}
    for task in client.iter_tasks(found["id"], detail=True):
        if (task.get("data") or {}).get("task_kind") != "contrast":
            continue
        for pred in task.get("predictions") or []:
            for result in pred.get("result") or []:
                name = result.get("from_name") or ""
                if ROW.match(name):
                    choices = (result.get("value") or {}).get("choices") or []
                    if choices:
                        out[f"{task['id']}|{name}"] = choices[0]
    return out


def consensus(cell: dict) -> tuple[str | None, bool, str]:
    """The agreed direction, whether the annotators agreed, and the provenance tier.

    Disagreement is disagreement, whatever tier it arrives in. An earlier version of this
    weighed answers at the strongest tier present and let a lone `changed` answer override
    an `accepted` one from the other reviewer -- recording the result as *unanimous*. That
    silently resolved 44 of 251 doubly-reviewed cells, 22 of them touching a sign, and it
    resolved them the wrong way at least once: on `84rGLhCbUJTh` one reviewer moved four
    patients-versus-controls comparisons to `absent` while the other accepted the signed
    pair, and a signed pair is what a cohort comparison is. The tier says how engaged a
    reviewer was; it is not evidence about who is right.

    So any direction disagreement marks the cell disputed and drops it from the scored set.
    Tier is used only to label a cell the reviewers already agree on, taking the strongest
    tier present -- which is what the tier split reports against.
    """
    directions = {a["direction"] for a in cell["answers"]}
    tier = next((t for t in TIERS if any(a["tier"] == t for a in cell["answers"])), "silent")
    if len(directions) == 1:
        return directions.pop(), True, tier
    return None, False, tier


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("data/gold/direction"))
    ap.add_argument("--prediction-history", type=Path,
                    default=Path("data/gold/direction-prediction-history.json"),
                    help="the row pre-fills as the reviewers saw them, keyed "
                         "'<task id>|<control>'. Used in preference to the live prediction, "
                         "which a later export overwrites")
    ap.add_argument("--freeze-history", type=Path,
                    help="write the live predictions to this path and exit, capturing them "
                         "before an export replaces them")
    ap.add_argument("--url", default=None)
    ap.add_argument("--token", default=None)
    args = ap.parse_args(argv)

    client = lsapi.Client(args.url, args.token)
    print(f"Label Studio at {client.base_url}")

    if args.freeze_history:
        frozen = freeze_predictions(client)
        args.freeze_history.parent.mkdir(parents=True, exist_ok=True)
        args.freeze_history.write_text(json.dumps(frozen, indent=1), encoding="utf-8")
        print(f"froze {len(frozen)} row prediction(s) to {args.freeze_history}")
        return 0

    history = None
    if args.prediction_history and args.prediction_history.is_file():
        history = json.loads(args.prediction_history.read_text(encoding="utf-8"))
        print(f"using {len(history)} frozen prediction(s) from {args.prediction_history}")
    bundle = collect(client, history=history)

    args.out.mkdir(parents=True, exist_ok=True)
    totals = Counter()
    by_tier = Counter()
    doubly = agreed = 0

    for paper, entry in sorted(bundle["papers"].items()):
        cells = []
        for key in sorted(entry["cells"]):
            cell = entry["cells"][key]
            direction, unanimous, tier = consensus(cell)
            if len(cell["answers"]) > 1:
                doubly += 1
                agreed += int(unanimous)
            cells.append({**cell, "direction": direction, "disputed": not unanimous,
                          "tier": tier})
            if direction and tier != "silent":
                totals[direction] += 1
                by_tier[tier] += 1
        payload = {
            "paper_id": paper,
            "source": "ns-review-contrast reviewer answers",
            "cells": cells,
            "analyses": entry["analyses"],
        }
        path = args.out / f"{paper}.direction.json"
        path.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
        signed = sum(1 for c in cells
                     if c["direction"] in SIGNED and c["tier"] != "silent")
        print(f"  {paper}: {len(cells)} cell(s), {signed} signed -> {path}")

    print(f"\ncollection: {bundle['stats']}")
    print(f"direction distribution (scorable tiers): {dict(totals)}")
    print(f"provenance: {dict(by_tier)}  "
          f"-- `changed` is the only tier independent of the prediction")
    print(f"signed (the Tier 1 denominator): {sum(totals[d] for d in SIGNED)}")
    if doubly:
        print(f"doubly reviewed cells: {doubly}, unanimous {agreed} "
              f"({agreed / doubly:.1%}) -- the only ceiling estimate available")
    else:
        print("no cell was reviewed twice: no inter-annotator ceiling available")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
