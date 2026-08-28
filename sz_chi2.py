"""MKDAChi2: are the case-control peaks reported MORE OFTEN than the corpus reports them?

The density maps test convergence against a null of uniform spatial distribution, and no
imaging literature is uniformly distributed -- so they flag wherever foci cluster, whether
or not the clustering has anything to do with diagnosis. Measured on this corpus: 91% of
the Control > SZ map falls inside the map built from every row group with no query at all.

Chi2 asks the question that separates them. Given two sets of studies, it tests whether the
PROPORTION reporting a focus at a voxel differs between them. With the case-control
contrasts as one set and the rest of the corpus as the other, a surviving voxel is one the
case-control literature reports disproportionately -- not merely often.

Chi2 assumes the two sets are independent samples, so the primary arm is DISJOINT BY STUDY:
one set is the studies carrying a contrast in this direction, contributing only those row
groups; the other is the studies carrying no such contrast, contributing everything they
have. The `overlapping` arm keeps every remaining row group regardless of which study it
came from, which is better powered and violates the assumption; both are reported because
the gap between them is the size of the violation.

    python sz_chi2.py
"""
from __future__ import annotations
import argparse, glob, json, time
from pathlib import Path

ASSUMED_N = 30
RELATIONS = {"patients_lt_controls": "patients < controls",
             "patients_gt_controls": "patients > controls"}


def add(data, study, points, n):
    held = data.setdefault(study, {"contrasts": {}})
    xs, ys, zs = zip(*points)
    held["contrasts"][str(len(held["contrasts"]))] = {
        "coords": {"space": "MNI", "x": list(xs), "y": list(ys), "z": list(zs)},
        "metadata": {"sample_sizes": [n]}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--texts", type=Path, default=Path("data/runs/schiz/texts"))
    ap.add_argument("--contrasts", type=Path,
                    default=Path("data/eval/sz_contrasts_v2.json"))
    ap.add_argument("--out", type=Path, default=Path("data/eval/meta-sz-chi2"))
    ap.add_argument("--radius", type=int, default=8)
    ap.add_argument("--alpha", type=float, default=0.05)
    args = ap.parse_args()

    import numpy as np
    from nimare.correct import FDRCorrector
    from nimare.dataset import Dataset
    from nimare.meta.cbma import MKDAChi2
    from nimare.utils import tal2mni

    # every parsed row group, keyed so the case-control ones can be held out
    corpus: dict[tuple[str, str], list] = {}
    for path in sorted(glob.glob(str(args.texts / "*" / "stage1" / "analyses.json"))):
        study = Path(path).parent.parent.name
        parsed = json.loads(Path(path).read_text()).get("analyses") or []
        import sys
        sys.path.insert(0, str(Path("study-schema/review").resolve()))
        import parse_tables
        for key, entry in zip(parse_tables.parse_keys(parsed), parsed):
            mni, tal = [], []
            for point in entry.get("points") or []:
                triple = point.get("coordinates")
                if not (isinstance(triple, list) and len(triple) == 3
                        and all(isinstance(v, (int, float)) for v in triple)):
                    continue
                space = (point.get("space") or "").upper()
                if space == "MNI":
                    mni.append(triple)
                elif space in ("TAL", "TLRC", "TALAIRACH"):
                    tal.append(triple)
            points = mni + (tal2mni(np.array(tal, dtype=float)).tolist() if tal else [])
            if points:
                corpus[(study, key)] = points

    rows = json.loads(args.contrasts.read_text())
    args.out.mkdir(parents=True, exist_ok=True)

    for slug, relation in RELATIONS.items():
        mine = [r for r in rows if r["relation"] == relation]
        held = {(r["study"], r["key"]) for r in mine}
        studies_with = {r["study"] for r in mine}

        focus: dict[str, dict] = {}
        for r in mine:
            points = list(r["mni"])
            if r["tal"]:
                points += tal2mni(np.array(r["tal"], dtype=float)).tolist()
            if points:
                add(focus, r["study"], points, r["n"] or ASSUMED_N)

        for arm in ("disjoint", "overlapping"):
            rest: dict[str, dict] = {}
            for (study, key), points in corpus.items():
                if (study, key) in held:
                    continue
                if arm == "disjoint" and study in studies_with:
                    continue
                add(rest, study, points, ASSUMED_N)

            name = f"{slug}_vs_corpus_{arm}"
            print(f"\n=== {name}")
            print(f"    set1 {len(focus):3d} studies / "
                  f"{sum(len(s['contrasts']) for s in focus.values()):4d} row groups"
                  f"   ·   set2 {len(rest):3d} studies / "
                  f"{sum(len(s['contrasts']) for s in rest.values()):4d} row groups")
            if min(len(focus), len(rest)) < 10:
                print("    an arm has fewer than 10 studies; not run")
                continue
            started = time.time()
            result = MKDAChi2(kernel__r=args.radius).fit(
                Dataset(focus, target="mni152_2mm"),
                Dataset(rest, target="mni152_2mm"))
            result.save_maps(output_dir=str(args.out), prefix=name)
            corrected = FDRCorrector(method="indep", alpha=args.alpha).transform(result)
            corrected.save_maps(output_dir=str(args.out), prefix=f"{name}_fdr")
            for label in sorted(corrected.maps):
                if "corr-FDR" not in label or not label.startswith("z"):
                    continue
                arr = corrected.get_map(label, return_type="array")
                arr = arr[np.isfinite(arr)]
                print(f"       {label.split('_desc-')[-1][:36]:36s} "
                      f"max {arr.max():5.2f} min {arr.min():6.2f}  "
                      f"|z|>1.96 {int((np.abs(arr) > 1.96).sum()):6d}")
            print(f"    {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
