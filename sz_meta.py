"""MKDA over the schizophrenia case-control contrasts, one map per direction.

The unit of a coordinate-based meta-analysis is a study, not a contrast: a paper
reporting four tables of patients-versus-controls differences contributes four row groups
of the same sample, and entering them as four studies weights that sample four times.
So contrasts are pooled per study before the estimator sees them.
"""
from __future__ import annotations
import argparse, collections, json, time
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--contrasts", type=Path, default=Path("data/eval/sz_contrasts.json"))
    ap.add_argument("--out", type=Path, default=Path("data/eval/meta-sz"))
    ap.add_argument("--radius", type=int, default=8)
    ap.add_argument("--measure-type", default="", help="restrict to one MeasureType")
    ap.add_argument("--fwe-iters", type=int, default=1000)
    args = ap.parse_args()

    import numpy as np
    from nimare.correct import FWECorrector
    from nimare.dataset import Dataset
    from nimare.meta.cbma import MKDADensity
    from nimare.utils import tal2mni

    rows = json.loads(args.contrasts.read_text())
    if args.measure_type:
        rows = [r for r in rows if r["measure_type"] == args.measure_type]

    buckets: dict[str, dict] = {"patients > controls": {}, "patients < controls": {}}
    for row in rows:
        points = list(row["mni"])
        if row["tal"]:
            points += tal2mni(np.array(row["tal"], dtype=float)).tolist()
        if not points:
            continue
        study = buckets[row["relation"]].setdefault(row["study"], {"contrasts": {}})
        index = str(len(study["contrasts"]))
        xs, ys, zs = zip(*points)
        study["contrasts"][index] = {
            "coords": {"space": "MNI", "x": list(xs), "y": list(ys), "z": list(zs)},
            "metadata": {"sample_sizes": [row["n"] or 30]}}

    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in buckets.items():
        foci = sum(len(c["coords"]["x"]) for s in data.values()
                   for c in s["contrasts"].values())
        print(f"\n=== {name}: {len(data)} studies, "
              f"{sum(len(s['contrasts']) for s in data.values())} contrasts, {foci} foci"
              + (f"  [measure_type={args.measure_type}]" if args.measure_type else ""))
        if len(data) < 10:
            print("   fewer than 10 studies; not run")
            continue
        started = time.time()
        dataset = Dataset(data, target="mni152_2mm")
        result = MKDADensity(kernel__r=args.radius, null_method="approximate").fit(dataset)
        slug = name.replace(" ", "_").replace(">", "gt").replace("<", "lt")
        if args.measure_type:
            slug += f"_{args.measure_type}"
        result.save_maps(output_dir=str(args.out), prefix=slug)
        stat = result.get_map("stat", return_type="array")
        stat = stat[np.isfinite(stat)]
        print(f"   MKDA r={args.radius}mm · max study overlap {int(stat.max())} of "
              f"{len(data)} · distinct stat values {len(np.unique(stat))}")
        # n_cores stays 1 deliberately. Measured on this corpus: 50 iterations take 4.4s
        # on one core, 6.2s on eight and 9.1s on sixteen -- each iteration is cheap enough
        # that process startup costs more than the work it distributes.
        corrected = FWECorrector(method="montecarlo", n_iters=args.fwe_iters,
                                 voxel_thresh=0.001, n_cores=1).transform(result)
        print(f"   FWE montecarlo, {args.fwe_iters} iters, {time.time() - started:.0f}s")
        corrected.save_maps(output_dir=str(args.out), prefix=f"{slug}_fwe")
        for label in sorted(corrected.maps):
            if "corr-FWE" not in label or not label.startswith("z"):
                continue
            arr = corrected.get_map(label, return_type="array")
            arr = arr[np.isfinite(arr)]
            print(f"      {label.split('_desc-')[-1][:34]:34s} max z {arr.max():5.2f}  "
                  f"voxels z>1.96 {int((arr > 1.96).sum())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
