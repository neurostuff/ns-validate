"""MKDA over the schizophrenia corpus with no query at all, plus the two case-control maps.

The pooled map is the control for the case-control ones. Those select on two things the
record supplies -- that an analysis contrasts a patient cohort with a control cohort, and
which way round -- and the question this answers is whether that selection does any work.
A map built from every parsed row group, regardless of what was tested, is what convergence
looks like with the query removed. If a case-control map reproduces it, the query selects
nothing and its peaks are wherever this literature reports coordinates in general.

The pooled arm is read from the table parse, not the records: an analysis that never
reached a record, or reached it without a direction, still contributes its rows. That is
what "indiscriminate" means here -- the only filter is which studies are in the corpus.

All three arms use FDR, so the comparison is between maps corrected the same way.

    python sz_pool_all.py
"""
from __future__ import annotations
import argparse, glob, json, time
from pathlib import Path

#: Stand-in per-study sample size for the pooled arm. MKDA weights a study by its N, and
#: the pooled map is a control rather than an estimate, so one constant is used for every
#: study rather than mining a number this pool has no query to attach it to. Uniform
#: weighting is the honest reading of "indiscriminate".
ASSUMED_N = 30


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
    ap.add_argument("--out", type=Path, default=Path("data/eval/meta-sz-fdr"))
    ap.add_argument("--radius", type=int, default=8)
    ap.add_argument("--alpha", type=float, default=0.05)
    args = ap.parse_args()

    import numpy as np
    from nimare.correct import FDRCorrector
    from nimare.dataset import Dataset
    from nimare.meta.cbma import MKDADensity
    from nimare.utils import tal2mni

    arms: dict[str, dict] = {}

    pooled: dict[str, dict] = {}
    groups = dropped = 0
    for path in sorted(glob.glob(str(args.texts / "*" / "stage1" / "analyses.json"))):
        study = Path(path).parent.parent.name
        for entry in json.loads(Path(path).read_text()).get("analyses") or []:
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
                else:
                    dropped += 1
            points = mni + (tal2mni(np.array(tal, dtype=float)).tolist() if tal else [])
            if points:
                groups += 1
                add(pooled, study, points, ASSUMED_N)
    print(f"pooled arm: {groups} row groups, {dropped} coordinates in an unnamed space")
    arms["pooled_unfiltered"] = pooled

    for row in json.loads(args.contrasts.read_text()):
        points = list(row["mni"])
        if row["tal"]:
            points += tal2mni(np.array(row["tal"], dtype=float)).tolist()
        if points:
            slug = ("patients_gt_controls" if row["relation"] == "patients > controls"
                    else "patients_lt_controls")
            add(arms.setdefault(slug, {}), row["study"], points, row["n"] or ASSUMED_N)

    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in arms.items():
        foci = sum(len(c["coords"]["x"]) for s in data.values()
                   for c in s["contrasts"].values())
        contrasts = sum(len(s["contrasts"]) for s in data.values())
        print(f"\n=== {name}: {len(data)} studies, {contrasts} row groups, {foci} foci")
        started = time.time()
        result = MKDADensity(kernel__r=args.radius,
                             null_method="approximate").fit(Dataset(data, target="mni152_2mm"))
        result.save_maps(output_dir=str(args.out), prefix=name)
        stat = result.get_map("stat", return_type="array")
        stat = stat[np.isfinite(stat)]
        print(f"    MKDA r={args.radius}mm · max study overlap {int(stat.max())} of "
              f"{len(data)} · distinct stat values {len(np.unique(stat))}")
        corrected = FDRCorrector(method="indep", alpha=args.alpha).transform(result)
        corrected.save_maps(output_dir=str(args.out), prefix=f"{name}_fdr")
        for label in sorted(corrected.maps):
            if "corr-FDR" not in label or not label.startswith("z"):
                continue
            arr = corrected.get_map(label, return_type="array")
            arr = arr[np.isfinite(arr)]
            print(f"       {label.split('_desc-')[-1][:30]:30s} max z {arr.max():5.2f}  "
                  f"voxels z>1.96 {int((arr > 1.96).sum())}   [{time.time()-started:.0f}s]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
