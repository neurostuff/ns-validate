#!/usr/bin/env python3
"""Census a set of built records: validator findings by kind, and the fill rates the
prompt revisions target.

A prompt change is judged on whether the structural gaps it names got rarer, not only on
whether direction accuracy moved. Direction accuracy sits at the human ceiling already, so
it can only detect a regression; the fill rates are where an improvement shows up.

    python census_records.py 'data/direction-bench/v2-rep1/records/*.extraction.json'
"""
from __future__ import annotations
import argparse, glob as globlib, json, re, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path("study-schema/review").resolve()))
sys.path.insert(0, str(Path("study-schema").resolve()))


def kind(message: str) -> str:
    """Collapse a finding to its rule, so a census counts rules and not paper names."""
    m = re.sub(r"^[A-Za-z]+\.[A-Za-z_]+\[\d+\][^:]*:\s*", "", message.strip())
    m = re.sub(r"`[^`]*`", "`X`", m)
    m = re.sub(r"\b[a-z]{3}_[a-z0-9_]+\b", "ID", m)
    m = re.sub(r"\d+", "N", m)
    return m[:110]


#: The prefix the prompt's rule-6 address table assigns each entity list. Conformance is
#: the direct measure of that block: an id is an address, and an address the model composes
#: freely does not survive to the next extraction of the same paper.
PREFIXES = {
    "groups": "grp_", "tasks": "tsk_", "assessments": "asm_", "regions": "reg_",
    "devices": "dev_", "acquisitions": "acq_", "preprocessings": "prp_",
    "model_estimations": "mod_", "inference_settings": "inf_", "measures": "mea_",
    "external_datasets": "ext_", "arms": "arm_", "timepoints": "tp_",
}
#: Analyses and Tables are excluded on purpose: the prompt tells the model not to choose
#: their ids, because `derive_analysis_ids` derives them from the table parse.


def local_ids(body):
    """(list name, local_id) for every entity whose id the model chose."""
    for name, prefix in PREFIXES.items():
        holder = body.get("design") if name in ("arms", "timepoints") else body
        for entity in (holder or {}).get(name) or []:
            if isinstance(entity, dict):
                got = value(entity.get("local_id"))
                if isinstance(got, str) and got:
                    yield name, prefix, got


def walk(node, path=""):
    if isinstance(node, dict):
        yield path, node
        for k, v in node.items():
            yield from walk(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}[{i}]")


def value(node):
    return node.get("value") if isinstance(node, dict) and "value" in node else node


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("records", nargs="+")
    ap.add_argument("--texts", type=Path, default=Path("data/texts"))
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()

    paths = sorted({p for pattern in args.records for p in globlib.glob(pattern)})
    paths = [Path(p) for p in paths if not p.endswith(".raw.json")]
    import schema_utils, validate_record
    classes = schema_utils.load_imported_classes(validate_record.EXTRACTION_SCHEMA)
    enums = schema_utils.load_imported_classes(validate_record.EXTRACTION_SCHEMA, "enums")

    findings = Counter()
    papers_with = Counter()
    totals = Counter()
    for path in paths:
        record = json.loads(path.read_text())
        body = record.get("study") or record
        totals["records"] += 1

        for name, prefix, got in local_ids(body):
            totals["local_ids"] += 1
            totals["local_ids_prefixed"] += got.startswith(prefix)

        analyses = body.get("analyses") or []
        totals["analyses"] += len(analyses)
        for a in analyses:
            if not isinstance(a, dict):
                continue
            if value(a.get("source_table_analysis")):
                totals["analyses_with_parse_key"] += 1
            if value(a.get("tables")):
                totals["analyses_with_tables"] += 1

        levels = [n for p, n in walk(body)
                  if isinstance(n, dict) and "level" in n and "term" in n]
        for lv in body.get("factor_levels") or []:
            pass
        for p, n in walk(body):
            if not isinstance(n, dict):
                continue
            # a FactorLevel is the node carrying `level` plus at least one reference list
            if "level" in n and any(k in n for k in ("arms", "groups", "timepoints",
                                                    "conditions", "regions")):
                totals["factor_levels"] += 1
                for k in ("arms", "groups", "timepoints", "conditions", "regions"):
                    if value(n.get(k)):
                        totals[f"level_{k}"] += 1

        try:
            validator = validate_record.Validator(classes, None, enums)
            validator.check_record(record)
            messages = validator.errors + validator.warnings
            totals["errors"] += len(validator.errors)
            totals["warnings"] += len(validator.warnings)
            totals["records_clean"] += not validator.errors
        except Exception as exc:
            findings[f"VALIDATOR CRASH: {type(exc).__name__}: {exc}"[:110]] += 1
            continue
        seen = set()
        for message in messages:
            k = kind(str(message))
            findings[k] += 1
            seen.add(k)
        for k in seen:
            papers_with[k] += 1

    print(f"{totals['records']} record(s), {totals['analyses']} analyses, "
          f"{totals['factor_levels']} factor levels")
    def rate(num, den):
        return f"{totals[num]:4d}/{totals[den]:4d} {totals[num]/totals[den]:6.1%}" if totals[den] else "  n/a"
    print(f"  local_ids using the prescribed prefix {rate('local_ids_prefixed', 'local_ids')}")
    print(f"  analyses with source_table_analysis  {rate('analyses_with_parse_key', 'analyses')}")
    print(f"  analyses with tables                 {rate('analyses_with_tables', 'analyses')}")
    for k in ("arms", "groups", "timepoints", "conditions", "regions"):
        print(f"  factor levels with {k:11s}       {rate(f'level_{k}', 'factor_levels')}")
    print(f"\n  {totals['records_clean']}/{totals['records']} records with no validator error; "
          f"{totals['errors']} error(s), {totals['warnings']} warning(s)")
    print(f"  top {args.top} finding(s) by count:")
    for k, n in findings.most_common(args.top):
        print(f"   {n:4d}  [{papers_with[k]:2d} paper(s)]  {k}")
    if args.json:
        args.json.write_text(json.dumps(
            {"totals": dict(totals), "findings": dict(findings),
             "papers_with": dict(papers_with)}, indent=1) + "\n")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
