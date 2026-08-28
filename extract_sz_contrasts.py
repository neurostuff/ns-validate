"""Pull SZ>HC and HC>SZ contrasts, with coordinates, from the schizophrenia records.

Reports the funnel, because the interesting number is not how many contrasts exist but
where the rest are lost: a coordinate-based meta-analysis needs a contrast, a direction,
a species, a placeable space and a joinable row group, and each of those loses papers.
"""
import json, glob, re, sys, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "study-schema" / "review"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "study-schema"))
import parse_tables
from pipeline.query import group_contrasts

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "data/runs/schiz")
RECORDS = sys.argv[2] if len(sys.argv) > 2 else "records"
NON_HUMAN = ("rat", "mouse", "mice", "macaque", "monkey", "primate", "rodent")

def v(n):
    return n.get("value") if isinstance(n, dict) and "value" in n else n
def fold(x):
    return re.sub(r"[^a-z0-9]+", "", str(x or "").lower())

def species_ok(record):
    said = {str(v(g.get("species")) or "").lower() for g in record.get("groups") or []
            if isinstance(g, dict)}
    said = {s for s in said if s}
    if not said:
        return True, "unstated"
    if any(a in s for s in said for a in NON_HUMAN):
        return False, "/".join(sorted(said))
    return True, "/".join(sorted(said))

def _sample_n(record, analysis_id):
    """Total N for this analysis, from `Analysis.groups[].n` -- the per-analysis count a
    CBMA weights by, which differs from the group entity's when a paper excludes."""
    total = 0
    for analysis in record.get("analyses") or []:
        if not isinstance(analysis, dict):
            continue
        if str(v(analysis.get("local_id"))) != analysis_id:
            continue
        for group in analysis.get("groups") or []:
            if not isinstance(group, dict):
                continue
            count = v(group.get("n"))
            if isinstance(count, dict):
                count = v(count)
            if isinstance(count, (int, float)):
                total += int(count)
    return total


c = collections.Counter(); rows = []
for f in sorted(glob.glob(str(ROOT / RECORDS / "*.extraction.json"))):
    study = Path(f).name.split(".")[0]
    record = json.loads(Path(f).read_text())
    c["records"] += 1
    contrasts = list(group_contrasts(record))
    if not contrasts:
        c["no patient-vs-control contrast"] += 1
        continue
    c["papers with a case-control contrast"] += 1
    ok, said = species_ok(record)
    if not ok:
        c["EXCLUDED not human"] += 1
        continue
    stage1 = ROOT / "texts" / study / "stage1" / "analyses.json"
    parsed = (json.loads(stage1.read_text()).get("analyses") or []) if stage1.is_file() else []
    # The same function build_record and the prompt use. An inline copy here agreed with
    # them by luck, and a fourth numbering is how the first misalignment happened.
    keyed = dict(zip(parse_tables.parse_keys(parsed), parsed))
    byname = collections.defaultdict(list)
    for entry in parsed:
        byname[fold(entry.get("name"))].append(entry)

    for contrast in contrasts:
        c["case-control contrasts"] += 1
        if contrast.direction not in ("positive", "negative"):
            c["  skipped: no direction"] += 1
            continue
        # the exact key first, the name second
        entry = keyed.get(contrast.source_key)
        used_key = contrast.source_key
        how = "source_table_analysis"
        if entry is None:
            same = byname.get(fold(contrast.analysis_name)) or []
            if len(same) == 1:
                entry, how = same[0], "unique name match"
                used_key = next((k for k, v in keyed.items() if v is entry), "")
            else:
                c["  skipped: no joinable row group" if not same
                  else "  skipped: name matches several row groups"] += 1
                continue
        mni, tal, dropped = [], [], 0
        for point in entry.get("points") or []:
            triple = point.get("coordinates")
            if not (isinstance(triple, list) and len(triple) == 3
                    and all(isinstance(x, (int, float)) for x in triple)):
                continue
            space = (point.get("space") or "").upper()
            if space == "MNI": mni.append(triple)
            elif space in ("TAL", "TLRC", "TALAIRACH"): tal.append(triple)
            else: dropped += 1
        c["dropped coordinates in an unnamed space"] += dropped
        if not (mni or tal):
            c["  skipped: no placeable coordinates"] += 1
            continue
        c[f"  INCLUDED ({'patients>controls' if contrast.direction=='positive' else 'controls>patients'})"] += 1
        c[f"  joined by {how}"] += 1
        rows.append({"study": study, "analysis": contrast.analysis,
                     "name": contrast.analysis_name[:70],
                     "patient": contrast.patient, "control": contrast.control,
                     "direction": contrast.direction, "relation": contrast.relation,
                     "measure": contrast.measure[:40], "measure_type": contrast.measure_type,
                     "join": how, "key": used_key, "species": said,
                     "mni": mni, "tal": tal,
                     "n": _sample_n(record, contrast.analysis)})
json.dump(rows, open(sys.argv[3] if len(sys.argv) > 3 else "data/eval/sz_contrasts.json", "w"))
for k, n in c.most_common():
    print(f"  {k:52s} {n}")
studies = collections.Counter(r["relation"] for r in rows)
print()
print("distinct studies per direction:")
for rel in ("patients > controls", "patients < controls"):
    print(f"  {rel:22s} {len({r['study'] for r in rows if r['relation']==rel})} studies, "
          f"{sum(1 for r in rows if r['relation']==rel)} contrasts, "
          f"{sum(len(r['mni'])+len(r['tal']) for r in rows if r['relation']==rel)} foci")
