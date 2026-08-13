# Six more papers: three aimed at the schema's blind spots, three drawn at random

The ten in [PAPERS.md](PAPERS.md) were picked to span fifteen axes. This set is picked
against a different target — **what the ten actually extracted into**, which is narrower
than what they were chosen for — plus a random control group, so that the next round of
review has something to compare curated difficulty against.

`data/ns-validate-6.pmids` is the machine-readable form.

---

## 1. Why these three

Tallying `details_type`, `acquisition_type` and `MeasureFamily` across the ten records
shows the schema surfaces nothing has ever been extracted into:

| slot | values reached by the ten | values never reached |
|---|---|---|
| `Analysis.details` | `MassUnivariateDetails` (35), `ConnectivityDetails` (26) | `DecodingDetails`, `ConjunctionDetails`, `LatentDecompositionDetails`, `SimilarityDetails`, `NotStructurableDetails`, `OtherAnalysisDetails` |
| `Acquisition.acquisition_type` | `MRI` (16), `FNIRS` (1), `EEG` (1) | `PET`, `OtherModality` |
| `Measure.family` | `functional_bold` (52), `structural_morphometry` (5), `perfusion` (4) | `molecular_imaging`, `diffusion`, `electrophysiology` |
| `Analysis.spatial_scope` | `whole_brain` (44), `roi` (17) | `searchlight` |

Note the second row against PAPERS.md's own axis table: `JzsUUQbDr2bm` was chosen as the
one `multivariate` paper and `QQCjAAT6SwwQ` for its EEG, and neither produced a
`DecodingDetails` or an `electrophysiology` measure. **An axis being covered by the screen
is not the same as the slot being filled by the extraction**, which is the gap this set
aims at.

The three were then screened out of the 8,054 tractable ns-pond studies by term lists for
those surfaces and chosen by reading abstracts:

| id | pmid | what it is | the surfaces it reaches |
|---|---|---|---|
| `DTpwdoGbjqsq` | 33523050 | *Investigating the Spatial Associations Between Amyloid-β Deposition, Grey Matter Volume, and Neuroinflammation in Alzheimer's Disease* — J Alzheimers Dis 2021 | **Two PET tracers on the same people** — ¹¹C-PiB for amyloid, ¹¹C-PK11195 for microglia — plus VBM. Three `Acquisition`s, two of them `PET` with different tracers and doses; `molecular_imaging` twice over, as `tracer_uptake` and `receptor_binding`. Also a **voxelwise ANCOVA whose covariate is another modality's image**, which is the derived-adjustment-set machinery with a real covariate in it. |
| `ngDTY5BgJUuX` | 36657967 | *Supramodal Representation of the Sense of Body Ownership in the Human Parieto-Premotor and Extrastriate Cortices* — eNeuro 2022 | `DecodingDetails` with **cross-decoding** (train visuotactile, test visuomotor), the only `searchlight` scope, `decoding_performance` against a chance reference — and on top of that a **2×2 within-subject factorial with both interaction contrasts reported**, which is the encoding my Label Studio annotations on the ten flagged most often. |
| `84rGLhCbUJTh` | 22558258 | *Abnormalities of White Matter Microstructure in Unmedicated Obsessive-Compulsive Disorder and Changes after Medication* — PLoS ONE 2012 | The only `diffusion` paper: **four parameter maps** (FA, AD, RD, MD) as four analyses of one acquisition. Plus drug-naive against previously-medicated subgroups, and a **within-person pre/post 12-week SSRI comparison** — the `Timepoint`-as-its-own-term shape that two of my annotations on the ten said was missing. |

## 2. How the three random ones were drawn

Uniformly from the same complete-artifact pool (10,799 studies after the pipeline's own
text-length bound and requiring at least one parsed coordinate table), seeded, then
filtered for meta-analyses and taken in draw order. Both gates from
[extraction-readme.md §1](../study-schema/extraction-readme.md) were applied by hand,
because **neither is implemented anywhere in this repo** — the section describes them and
no code runs them.

Of the first twelve drawn, one was skipped: `4Lgg6c6jJ9HY` (28243099), whose title says
"a meta-analysis" while PubMed does not label it `Meta-Analysis` and the record is not
MEDLINE-indexed. That is exactly the "unlabelled, title says" cell the readme's table
sizes at 6 in 68, arriving on the fifth draw.

**The title gate needs one repair.** Draw 20, `2bAKxmWBQxRT`, is titled "…A neuroimaging
meta‐analysis" with U+2010 HYPHEN, not ASCII `-`. `"meta-analysis" in title.lower()` does
not match it. Normalize hyphen and dash variants before the test, or the gate silently
misses every paper whose publisher typesets the hyphen.

| id | pmid | what it is |
|---|---|---|
| `SULKxviGFurw` | 38762635 | *Elucidating the underlying components of metacognitive systematic bias in the human dorsolateral prefrontal cortex and inferior parietal cortex* — Sci Rep 2024. Judgments-of-learning fMRI, univariate plus MVPA plus DCM. |
| `6oTrCJA43Jcd` | 27695408 | *Resting-State Time-Varying Analysis Reveals Aberrant Variations of Functional Connectivity in Autism* — Front Hum Neurosci 2016. ABIDE I, group ICA and sliding-window dynamic connectivity. |
| `YwwKWoEFwY3G` | 38154102 | *Age-related alterations in the oscillatory dynamics serving verbal working memory processing* — Aging 2023. **MEG**, Sternberg task, whole-brain age correlations per frequency band. |

The random draw landed a second `electrophysiology` paper and a second decoding paper
without being asked to, and it landed the two hardest cases in the set for a different
reason — see §5.

## 3. What the pipeline produced

Stage 1 re-parsed 21 coordinate tables. Fresh agrees with the pond on five of six papers;
on `DTpwdoGbjqsq` it returns **5 analyses against the pond's 16**, the pond having made
each anatomical row of a five-table result its own analysis — the same `over_split` the
`rxaz3qhEmJhx` case shows, arriving again from the corpus.

Luna at low effort, all five stages, `2026-08-12`. Every record validates. Then reviewed
against the paper by hand, with each correction carrying its reason in
`corrections/<id>.corrections.json`:

| id | ops | fields | spans | analyses | tasks |
|---|---:|---:|---:|---:|---:|
| `DTpwdoGbjqsq` | 29 | 228 → 284 | 197 → 235 | 5 → 5 | 234 |
| `ngDTY5BgJUuX` | 43 | 382 → 414 | 221 → 275 | 10 → 10 | 338 |
| `84rGLhCbUJTh` | 21 | 245 → 410 | 197 → 338 | 4 → 10 | 353 |
| `SULKxviGFurw` | 24 | 179 → 310 | 147 → 275 | 4 → 8 | 245 |
| `6oTrCJA43Jcd` | 36 | 158 → 240 | 97 → 190 | 1 → 3 | 206 |
| `YwwKWoEFwY3G` | 4 | 251 → 221 | 144 → 162 | 3 → 5 | 218 |
| **total** | **157** | **1,443 → 1,879** | **1,003 → 1,475** | **27 → 41** | **1,594** |

`YwwKWoEFwY3G` is the only record that shrank, because ten of its `Region`s were deleted
— see §5.

## 4. What the corrections were, by kind

Unlike the ten's first run, where all 54 errors were shape errors and none was a wrong
value, most of these are wrong claims rather than wrong forms.

**A model estimation standing behind several design matrices — 3 papers.** The worst was
`DTpwdoGbjqsq`, where one `ModelEstimation` carried group, TIV, PiB SUVR, PK11195 BP and
grey matter volume as a single term list that four analyses named. Since the adjustment
set is derived from the term list, a bare two-sample t-test of PK11195 BP claimed to have
controlled for amyloid load and grey matter volume, neither of which is in that model.
Split into the five the paper describes. `ngDTY5BgJUuX` and `SULKxviGFurw` had the same
error over a functional localizer and an MVPA respectively.

**A dependent variable recorded as a term.** `term-gm` and `term-pk11195` on
`DTpwdoGbjqsq`, `term-parameter` (FA/AD/RD/MD) on `84rGLhCbUJTh`. As a term, the thing
being measured lands in its own analysis's derived adjustment set.

**A signed cell where the analysis reports no sign — 3 analyses.** All three searchlight
decoding analyses in `ngDTY5BgJUuX` signed one class positive and the other negative. A
classifier discriminates without reporting which class a region prefers; this is the
readme's "tested undirectionally" row, so both levels take `unstated` and the kind derives
`omnibus`. Omitting the cells instead would have dropped the decoded factor into the
adjustment set. `DecodingDetails.classes` — the slot the schema provides for saying what
was told apart, explicitly non-directional — was empty on all three, so with the signs
removed there would otherwise have been nothing left saying what the classifier
distinguished.

**An analysis that is not one.** `6oTrCJA43Jcd`'s single `Analysis` was Table 4, the peak
coordinates of the ICA component maps — no inferential test, and a lone `positive` cell on
a one-level factor. Meanwhile all three of the paper's actual comparisons were absent.

**A whole analysis family missing — 3 papers.** `84rGLhCbUJTh`'s pre/post SSRI ANOVAs
(its `me-treatment` was declared, given a timepoint factor, and referenced by nothing),
`SULKxviGFurw`'s MVPA and DCM, `6oTrCJA43Jcd`'s dwell-time and connectivity comparisons.

**Provenance flattened to one value — 3 papers, 29 regions.** `functional_localizer` was
written for clusters the study's own analyses produced in `SULKxviGFurw` (5) and
`6oTrCJA43Jcd` (14), and `unstated` in `YwwKWoEFwY3G` (10). `definition_method` is what a
reader judges circularity on, and calling a contrast-derived cluster an independent
localizer hides exactly what it exists to show.

**Dangling entities.** Three `Timepoint`s on `DTpwdoGbjqsq` for what are one MRI and two
PET sessions of a cross-sectional study, making it read as longitudinal; a redundant
four-level condition factor on `ngDTY5BgJUuX` that was the only thing referencing its four
`Condition`s, so the conditions moved onto the factor levels that span them.

**Facts read off the wrong population.** `6oTrCJA43Jcd`'s group ages were the whole NYU
ABIDE site's ranges (6.5–31.8 and 7.1–39.1) beside an inclusion criterion of "aged 7–18".
`84rGLhCbUJTh`'s `acquired_count` was 27 − 2 where the paper says the two who declined the
scan "were not counted within the OCD sample total of 27" — contradicting the record's own
df of 48.

**A cell naming a level its term does not declare — 2 papers.** `level: "AD"` against a
`FactorLevel` of `"AD group"`. Invariant 3 joins on the string, so neither side resolved.
The structural validator does not check this; it is the code check §3 item 3 asks for.

**Shape errors — 3 papers.** `interpretations` holding a string rather than a one-element
list, on all ten analyses of `ngDTY5BgJUuX` and all four of `SULKxviGFurw`; `PET` given a
`number_of_volumes` it does not declare; a `clusterwise_threshold_value` marked `extracted`
with no value. All four are the collapsed-wrapper family PAPERS.md describes, and
`interpretations` is a candidate for the deterministic repairs `build_record.py` already
performs.

## 5. What this set found out about the tooling

**`validate_record.py` misses a scalar on an enum-backed list wrapper.** It caught
fourteen `ExtractedStringList` values that were strings, and passed
`Task.response_mode: "button_press"` where `ExtractedResponseModeList` wants a list. The
must-be-a-list check sits after an early return taken when the declared range is not a
scalar type, and an enum range is not one. `Task.response_mode` is named in
extraction-readme.md §2 as one of the list wrappers, so the gap is on a documented field.

**Neither meta-analysis gate exists in code.** §1 of extraction-readme.md specifies both,
`select_papers.py` implements neither, and nothing else in the repo mentions
`Meta-Analysis`. Both were applied by hand here. See §2 for the hyphen bug the title gate
has when it is written.

**A coordinate table can belong to no analysis, and the record has no way to say so.**
`6oTrCJA43Jcd`'s Table 4 is the peak locations of its 54 ICA components. They are not the
foci of any contrast — they locate the *nodes* of the connectivity results — so they went
into each `Region.description`, which is where extraction-readme.md keeps a region's
defining geometry. Table 4 then belongs to no analysis. That is the honest state and
`emit_table` still produces a task for it (it emits for every table stage 1 parsed, not
only referenced ones), so a reviewer can record the verdict. But nothing in the record
distinguishes "this table has no owning analysis" from "we failed to attach it".

**`Region` has no home for a reported cluster.** `Analysis.regions` is a search-space
restriction, and `validate_record.py` rejects a `whole_brain` analysis that names any —
which is right. So the ten `Region`s `YwwKWoEFwY3G` declared for its significant clusters
were unreachable by construction and duplicated the fifteen rows of its coordinate table.
Deleted. Extractors will keep making these; a note in the schema description would be
cheaper than reviewers deleting them one entity task at a time.

**Two known limits were hit by the random draw, not the curated three.** `SULKxviGFurw`'s
DCM reports connections at posterior probability > 0.95 and `InferenceSettings` is
frequentist throughout, so the criterion went into `model_representation_notes`.
`YwwKWoEFwY3G`'s results are indexed by frequency band, which has no slot and lives in
`Measure.specific_metric` — and that is load-bearing rather than cosmetic here: the band
is the only thing distinguishing its five analyses from one another, and it is *why* the
extraction's three-analysis split was wrong. Its encoding analysis held a positive theta
correlation and a negative alpha correlation in one record, so its single cell had to be
`unstated` and the paper's headline direction was unrecoverable. `audit_records.py`
independently flagged that row-group as needing splitting.

**The review-layer test fixture is a hostage to paper ids.** `_synced_paper()` in
`tests/test_review_layer.py` takes "the first paper, by id, with every artifact", and
`6oTrCJA43Jcd` sorts ahead of every existing id, so adding it silently re-pointed the whole
120-test module at it. One test then failed —
`test_a_contrast_marks_the_rows_its_table_task_attributed_to_it`, whose own message reads
"the premise of this test changed: no contrast marks a row". It is right: no analysis in
that record owns a coordinate table, for the reason two paragraphs up, so there is no row
marking to check the two views of against each other. The record is not wrong and the test
is not wrong; the fixture is. It wants the first paper that has what the suite exercises,
not the first paper that parses.

Three further failures are corpus properties rather than regressions — they are present in
the untouched model output too. `84rGLhCbUJTh`'s Table 2 and `SULKxviGFurw`'s Table 1 both
repeat a coordinate triple across sections (the left medial superior frontal gyrus peak
appears under both RD and MD; the dlPFC peak under both JOL conditions), so row attribution
by triple is ambiguous and `sequential_partition` leaves rows contested — 13 of 15 rows
unowned for `SULKxviGFurw`. That is the `table` task's whole purpose, arriving as a test
failure. And `link_analyses` scores an analysis 1.0 against a stage-1 name it does not
equal on `YwwKWoEFwY3G`, before and after the split, so its "a perfect score has to mean
the names agreed" invariant does not hold for these names.

**Open vocabularies did their job.** Five distinct off-vocabulary values were written
rather than forced into the nearest permissible one: `ModelFamily` has no value for a
`multiclass linear support vector machine`, a `linear discriminant analysis`, `dynamic
causal modelling` or `ICA`, and `ConnectivityMethod` none for a `time-varying
sliding-window correlation between ICA components`. These are the vocabulary-growth
evidence §2 asks to accumulate, and they say something specific: four of the five are the
same gap, that `ModelFamily`'s six values describe regression-family models and the
multivariate and generative methods in this set have nowhere to sit.
