#!/usr/bin/env python3
"""MKDAChi2 comparing the two case-control directions against each other.

The recall-robust comparison. Testing a direction against the rest of the corpus asks
whether its peaks are reported disproportionately, but the answer moves with the query's
recall: every case-control contrast the query failed to recognise lands in the comparison
set and carries the signal being tested for. Measured on this corpus, recall against the
row-group names is 82% on coordinate-carrying groups and the resulting contamination is
under 1.5% of the comparison set -- but the name reference can only find misses it can
read, so that is a floor.

Comparing the two directions to each other does not have that failure mode. Both sets come
from the same query, so a systematic failure to recognise case-control contrasts drops
studies out of both arms rather than moving them from one arm into the other. A surviving
voxel means the hyperactivation literature reports it more often than the hypoactivation
literature does, which is a claim imperfect recall does not manufacture.

What it cannot escape is that a paper usually reports BOTH directions, so the two sets share
studies and chi2 assumes they do not. Hence two arms: `disjoint` keeps only papers reporting
a single direction and satisfies the assumption; `overlapping` uses everything and does not.

    python sz_chi2_directions.py
"""
from __future__ import annotations
import argparse, json, time
from pathlib import Path

GT, LT = "patients > controls", "patients < controls"


def add(data, study, points, n):
    held = data.setdefault(study, {"contrasts": {}})
    xs, ys, zs = zip(*points)
    held["contrasts"][str(len(held["contrasts"]))] = {
        "coords": {"space": "MNI", "x": list(xs), "y": list(ys), "z": list(zs)},
        "metadata": {"sample_sizes": [n]}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--contrasts", type=Path,
                    default=Path("data/eval/sz_contrasts_v2.json"))
    ap.add_argument("--out", type=Path, default=Path("data/eval/meta-sz-chi2-dir"))
    ap.add_argument("--radius", type=int, default=8)
    ap.add_argument("--alpha", type=float, default=0.05)
    args = ap.parse_args()

    import numpy as np
    import nibabel as nib
    from scipy import ndimage
    from nimare.correct import FDRCorrector
    from nimare.dataset import Dataset
    from nimare.meta.cbma import MKDAChi2
    from nimare.utils import tal2mni

    rows = json.loads(args.contrasts.read_text())
    with_gt = {r["study"] for r in rows if r["relation"] == GT}
    with_lt = {r["study"] for r in rows if r["relation"] == LT}
    print(f"studies: {len(with_gt)} with SZ>Control, {len(with_lt)} with Control>SZ, "
          f"{len(with_gt & with_lt)} with both, "
          f"{len(with_gt - with_lt)} only SZ>Control, {len(with_lt - with_gt)} only Control>SZ")
    args.out.mkdir(parents=True, exist_ok=True)

    for arm in ("disjoint", "overlapping"):
        keep_gt = (with_gt - with_lt) if arm == "disjoint" else with_gt
        keep_lt = (with_lt - with_gt) if arm == "disjoint" else with_lt
        sets: dict[str, dict] = {GT: {}, LT: {}}
        for row in rows:
            keep = keep_gt if row["relation"] == GT else keep_lt
            if row["study"] not in keep:
                continue
            points = list(row["mni"])
            if row["tal"]:
                points += tal2mni(np.array(row["tal"], dtype=float)).tolist()
            if points:
                add(sets[row["relation"]], row["study"], points, row["n"] or 30)

        gt, lt = sets[GT], sets[LT]
        print(f"\n=== {arm}: set1 SZ>Control {len(gt)} studies / "
              f"{sum(len(s['contrasts']) for s in gt.values())} groups   ·   "
              f"set2 Control>SZ {len(lt)} studies / "
              f"{sum(len(s['contrasts']) for s in lt.values())} groups")
        if min(len(gt), len(lt)) < 10:
            print("    an arm has fewer than 10 studies; not run")
            continue

        started = time.time()
        result = MKDAChi2(kernel__r=args.radius).fit(
            Dataset(gt, target="mni152_2mm"), Dataset(lt, target="mni152_2mm"))
        corrected = FDRCorrector(method="indep", alpha=args.alpha).transform(result)
        corrected.save_maps(output_dir=str(args.out), prefix=f"directions_{arm}")
        print(f"    fit + FDR in {time.time() - started:.0f}s")

        path = (args.out / f"directions_{arm}_z_desc-association_level-voxel_"
                           f"corr-FDR_method-indep.nii.gz")
        img = nib.load(str(path))
        arr = img.get_fdata()
        for sign, label in ((1, "reported MORE by SZ>Control"),
                            (-1, "reported MORE by Control>SZ")):
            mask = (arr * sign) > 1.96
            if not mask.sum():
                print(f"    {label}: none survive FDR")
                continue
            lab, n = ndimage.label(mask)
            found = []
            for i in range(1, n + 1):
                sel = lab == i
                pk = np.unravel_index(np.argmax(np.where(sel, arr * sign, -np.inf)),
                                      arr.shape)
                mni = nib.affines.apply_affine(img.affine, np.array(pk, dtype=float))
                found.append((int(sel.sum()), float(arr[pk]), mni))
            print(f"    {label}: {int(mask.sum())} voxels in {n} cluster(s)")
            for vox, z, mni in sorted(found, key=lambda r: -r[0])[:8]:
                print(f"       ({mni[0]:6.0f},{mni[1]:5.0f},{mni[2]:5.0f})  "
                      f"z={z:6.2f}  {vox * 8:6d} mm3")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
