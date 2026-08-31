# Adjudicating the ten records: what the extraction got wrong, and why

The ten records in [PAPERS.md](PAPERS.md) all validate. That means they are legal
records, not that they are true ones — `validate_record.py` answers "is this a
well-formed record?" and nothing in the pipeline answers "is this record about the paper
it came from?". This is the second question, asked by reading the papers.

**The corrected records are what `validate.neurostore.xyz` now serves.** Every corrected
record carries `extractor_model: claude-opus-5`, `extractor_version: adjudicated-0.1.0`
in its `extraction_metadata`, so it is honestly a second model's output and not a
laundered copy of the first's. The reviewer's job is unchanged: adjudicate *these*, with
the same suspicion. The untouched pipeline output is kept beside each one as
`<id>.extraction.raw.json`.

Every correction is a numbered operation carrying its own reason in
[`corrections/<id>.corrections.json`](../corrections), applied by
[`adjudicate.py`](../adjudicate.py). Nothing was edited by hand into a record.

---

## What was actually done

| | |
|---|---|
| read closely, corrected field by field | `aVGe9BmFTMDR`, `TgcHKMRfrVog`, `7HPLh5nJzmP5`, `QQCjAAT6SwwQ` — **108 corrections** |
| systemic fixes applied to all ten | coordinate space ×40, `acquisition_type` ×4, wrapper repairs ×36, evidence invariant ×14 |
| audited mechanically, no correctable error found | the other six |

**This is not a claim that the other six are correct.** They passed
[`audit_records.py`](../audit_records.py) and I read their structures, but I did not read
those six papers end to end against every field. Treat the six as pipeline output that
survived a screen, and the four as adjudicated.

---

## The errors, and where each one comes from

### 1. Whole-sample demographics stamped onto every subgroup — *the worst one*

`aVGe9BmFTMDR` reports demographics for "All (N = 49)" and for the parent trial, and for
nothing else. The extraction copied that row onto all four response subgroups: age
56.0 (SD 11.9, range 27–78), 39 male, 40 Caucasian, appearing four times over.

Anyone pooling this record counts the same 49 Veterans four times. It validates
perfectly, every span resolves, and every number is genuinely in the paper — it is just
attached to the wrong thing.

**Where it comes from.** The prompt asks for a `Group` record per cohort and the paper
offers one demographics table. Nothing in the schema or the prompt says *a value belongs
to the cohort the source attributes it to, and to no other*. The evidence span even
encodes the error faithfully: the quote is the whole-sample row.

**Fix.** A prompt rule — a demographic that the source states for the whole sample
belongs to a `Group` representing the whole sample, and the subgroups take
`not_reported`. Worth a schema note on `Group` too, since this is the single most
damaging error class for meta-analysis and the least visible.

### 2. Coordinate space unreported when the paper states it, 40 times

Every analysis in nine of the ten papers left `coordinate_space` empty. All ten papers
are MNI and say so.

**Where it comes from — and this one is diagnosable exactly.** Stage 1 already parses a
space for every coordinate, and got MNI for all 197 points across the ten papers with no
disagreement. Stage 3's prompt *injects* that space. But it injects it framed as a hint:

> The `space` and `statistic` notes are what the results table showed — confirm them

and the accompanying comment says they are "offered as hints to confirm, not values to
copy". The hedge was written to stop the model copying a bad parse. It worked: the model
stopped copying the good ones too, and declined to confirm 50 of 57 times.

**Fix, applied.** `derive_coordinate_spaces()` in `build_record.py` fills the slot from
stage 1 when every point behind the analysis agrees, and leaves a genuinely mixed-space
paper for a human. A fact this deterministic should not be routed through a model that
has been told to distrust it, any more than `Table.caption` is. This removed 40 of the
72 audit findings at a stroke.

### 3. Cross-references that resolve but are wrong

Three distinct instances, none of which any validator can see, because a reference is
checked for *resolving* and all of these resolve:

- **`7HPLh5nJzmP5`** — `model_fmri_second_level` was emitted **with no terms at all**, so
  all four fMRI analyses reached across modalities and used `term_fnirs_group` from the
  fNIRS mixed-effects model. In the one paper here that acquires both fNIRS and fMRI,
  every fMRI result was attributed to an fNIRS regressor. The same cells also claimed
  level `active` for what is a one-sample t-test over the full patient sample.
- **`TgcHKMRfrVog`** — the aSCC pre>post contrast pointed at `term_racc_seed`.
  `term_ascc_seed` existed and was referenced by nothing, so the seed the analysis is
  *named after* was the one term never used. Separately, six of nine analyses declared
  the subject-level GLM as their model when they are second-level tests; neither
  second-level model existed, and the change-vs-BDI analyses used `term_bdi` (baseline
  severity) for what is percent improvement.
- **`QQCjAAT6SwwQ`** — `term_group`, `term_age`, `term_sex`, `term_education` were each
  declared **twice**, once in each of two mixed-effects models. Both declarations
  resolve, so a `Cell.term` of `term_group` names two different `ModelTerm`s and the
  record cannot say which model's group effect it means.

**Where they come from.** `local_id` is a flat namespace with no uniqueness check, and
the prompt's entity pass and analysis pass are separate calls — pass 2 references ids it
did not create and cannot see being reused. The covariate case is the giveaway: two
models that share `age` and `sex` produce a collision with nothing looking wrong.

**Fix, applied.** `check_local_ids()` now reports a `local_id` declared more than once.
`audit_records.py` flags a cell naming a term that belongs to a different model than the
analysis declares. Both are checks, not repairs — renaming would break references, so a
human decides.

### 4. Thresholding described in one sentence and recorded nowhere

`7HPLh5nJzmP5` left `inference_settings` **entirely absent** on all four analyses, with
the methods saying "Voxels surviving a cluster-level corrected threshold of p < .05 …
using an initial cluster-forming threshold of p < .001". `TgcHKMRfrVog` gave a cluster
threshold but dropped `k = 163`, stated once.

**Where it comes from.** Thresholding is stated once in Methods and applies to every
analysis; the extraction is analysis-scoped and re-derives it per analysis from a table
that does not restate it. The same shape as the coordinate-space failure: a study-level
fact asked for at analysis level.

### 5. Scanner and field strength named and not recorded

Both `TgcHKMRfrVog` ("two 3T SignaHDx scanners … General Electric Medical Systems") and
`7HPLh5nJzmP5` ("a 3 T scanner (Philips Achieva, Philips Medical Systems …)") name the
manufacturer, model and field strength in one sentence and left all three empty.

---

## What the extraction got right, and it is worth saying

- **Crossover designs.** Both `rxaz3qhEmJhx` (THC) and `xevP8UDRAVh9` (heroin) attached
  their arms to `FactorLevel.arms` and left `Group.arm` empty — exactly what the schema
  prescribes ("crossover: … the arm is a property of a Condition here, not of a Group").
  My first audit check flagged this as an error; **the check was wrong, not the record.**
  That is a non-trivial piece of schema reasoning and the model did it unprompted on
  both papers.
- **Analysis enumeration** matched stage 1 on every paper.
- **Vocabulary conformance** was total: across 3,450 fields, no off-vocabulary value.
- **Group counts** were right wherever the paper stated them per cohort, including the
  four-subgroup structure in `aVGe9BmFTMDR` and the funnel in `TgcHKMRfrVog`.

---

## Schema gaps: things no correction can fix

These survived adjudication because the schema has nowhere to put them. Each is a
decision for whoever owns the schema, not an extraction defect.

### A. A seed's provenance is unrecordable when the analysis is whole-brain

`RoiDefinition` has exactly the value this needs — `same_study_analysis`, "defined from
another analysis in the same study, so the region is not independent of the reported
effect" — but `not_applicable` is *required* whenever `spatial_scope` is `whole_brain`.

A seed-based connectivity map is whole-brain in scope and has an ROI whose independence
is the whole question. In `aVGe9BmFTMDR` the seeds are centroids of the responders' own
stimulation locations, so the ROI is derived from the response variable it explains. In
`TgcHKMRfrVog` the longitudinal ROIs come from the study's own baseline peaks. Both are
circular, both are stated plainly in the papers, and in both the schema forces
`not_applicable` — the value that means "there is no ROI to worry about".

I recorded each in `model_representation_notes`, which is free text and the only slot
that survives export. **`RoiDefinition` is conflating the inference restriction with the
ROI's provenance; they need separating.**

### B. A cohort that defines an ROI is attached to nothing

After correcting `aVGe9BmFTMDR`, its four response subgroups are analysed by no
analysis — correctly, since they contributed the seed centroids and the connectivity was
estimated over all 49. But there is no way to say *that*. `AnalysisGroup` links a cohort
to an analysis in the role "this is who was analysed", and there is no second role for
"this is who defined the region". The subgroups now look orphaned.

### C. A tested null survives only if the authors tabulated it

`baseline-run.md` records this as "a tested null result has nowhere to go". On these ten
papers that is too strong, and the narrower version is more useful.

A tested null **is** an analysis — specified, run, reported, yielding no coordinates — and
the schema represents one perfectly well. `TgcHKMRfrVog` contains four:

```
[2] Baseline rsFC with BA25                               group_mdd, n=30,  0 foci
[4] CBT change: rsFC with aSCC, percent reduction in BDI  group_mdd, n=19,  0 foci
[6] CBT change: rsFC with rACC, percent reduction in BDI  group_mdd, n=19,  0 foci
[8] CBT change: rsFC with BA25, pre > post vs change BDI  group_mdd, n=19,  0 foci
```

They survived because the authors gave each one a row in Table 1 reading
`No suprathreshold clusters`. Stage 1 read the row-group, made an analysis, and found no
coordinates in it. The record says "tested in 30 patients, no foci", which is right.

What is lost is a null reported **only in prose**. The same paper has two: the HV-versus-MDD
baseline ANCOVA ("yielded no significant results") and Hypothesis 3 ("Whole-brain baseline
rsFC with SCC did not predict clinical improvement"), the latter with a leave-one-out
statistical-learning apparatus behind it. Neither appears in a table, so neither exists in
the record — and that, not any schema limitation, is why `group_hv` is analysed by nothing.

So the constraint is that extraction reads tables, and whether a null is recoverable
depends on an authorial convention that varies between papers. Worth knowing before the
"group analysed by nothing" flag is read as an extraction defect: here it is a faithful
report of what the paper tabulated.

### D. `Cell.direction` demands a sign from tests that have none

`QQCjAAT6SwwQ` reports group-by-stage interactions as χ² with post-hoc p-values per
sleep stage. A χ² omnibus is unsigned by construction. Six analyses therefore carry no
signed direction on any cell, and `unstated` — "the source does not say" — is
indistinguishable from "the model did not look". `Direction` has `not_applicable`, and
the record uses it for the stage cells but `unstated` for the group cells, inconsistently.
**The vocabulary needs to separate "unsigned by construction" from "not stated".**

> **Resolved, and not the way this asked.** The inconsistency was real and is now
> unconstructable: `not_applicable` was re-cut to mean only a level the contrast was taken
> *within*, which sits on both sides at once, so every unsigned cell of a χ² or F is
> `unstated` and there is no second value to be inconsistent with
> (`representing-models.md` §4). That merges the two facts this asked to separate — but
> not the distinction, which was never in `Direction` to begin with. "Unsigned by
> construction" is a property of the *test*, and the record already states it in
> `Effect.statistic.family`: `unstated` beside `chi_square` or `f` is a test that could
> not have a sign, `unstated` beside `t` or `z` is a sign the paper or the extractor did
> not supply. Putting it on `Direction` as well would have made one fact answerable in two
> places, which is the failure this document names twice elsewhere.

> **Resolved again, this time the way this asked.** `Direction` now carries `undirected`
> for a test that yields no sign at all and `unstated` for a sign that exists and was
> withheld, with `held` left holding the both-sides case that `not_applicable` was cut
> down to above. So this paper's χ² cells are `undirected` and nothing has to be read off
> `Effect.statistic.family` to know it. The objection above still stands on its own terms
> — the family is where the *test* is stated, and it remains the only place — but a cell
> that cannot be signed and a cell whose sign was not printed are different claims about
> the cell, and one value could not carry both.

### E. `Allocation` cannot describe a single-arm trial with a comparison cohort

`TgcHKMRfrVog` gives CBT to patients and scans healthy volunteers twice with no
intervention. `single_arm` means "every participant received the same thing" — false
here. `non_randomized` is what I chose, and it is not really right either: nobody was
*allocated* to being healthy. The schema conflates intervention arms with comparison
cohorts.

---

## Changes made to the pipeline as a result

| where | what |
|---|---|
| `build_record.derive_coordinate_spaces` | fills `coordinate_space` from stage 1's parsed points |
| `build_record.check_local_ids` | reports a `local_id` declared more than once |
| `audit_records.py` | new; ten checks for "is this record about this paper?" |
| `adjudicate.py` | new; renders a record readably, applies corrections with resolved quotes |

`audit_records.py` is the reusable part. Each check exists because the mistake was found
by hand in a real record first, so the list is empirical. It took the ten records from
72 findings to 11, and the 11 that remain are the schema gaps above — which is the right
place for it to bottom out.
