# The review set: ten papers chosen to stress the schema

Selected by [`select_papers.py`](../select_papers.py) from the 11,579 ns-pond studies that
carry a complete pubget artifact set. The method — index, keyword screen, model screen,
greedy axis cover — is in [DEPLOYMENT.md §5](DEPLOYMENT.md#5-choosing-the-ten-papers);
the axis definitions and their term lists are in `AXES` in the script, next to the schema
slots each stands for.

The three `bench-baseline.pmids` papers were picked for being clean, so that "a failure
here is an extraction defect, not a schema gap". **This set is picked for the opposite
property.** Every paper here should be hard in a way the baseline is not, and between
them they should reach the parts of the schema nothing has been extracted into.

`data/ns-validate-10.pmids` is the machine-readable form: `pmid⇥neurostore_id⇥axes`.

---

## The papers

| # | id | pmid | what it is | why it is here |
|---|---|---|---|---|
| 1 | `TgcHKMRfrVog` | 32284075 | *Depression-related anterior cingulate prefrontal resting state connectivity normalizes following cognitive behavioral therapy* — Eur Psychiatry 2020 | A behavioural intervention with pre/post scans on **unmedicated** patients. `Arm.arm_kind=behavioural_intervention`, two `Timepoint`s, and a `medication_status` that is stated rather than assumed. |
| 2 | `JzsUUQbDr2bm` | 30464473 | *Structural and functional brain abnormalities in drug-naive, first-episode, and chronic patients with schizophrenia: a multimodal MRI study* — Neuropsychiatr Dis Treat 2018 | **Three patient cohorts by illness stage plus controls**, structural *and* resting-state, and an SVM classifier. Exercises `medication_status=drug_naive` against `medicated`, two `MeasureFamily`s, and `DecodingDetails` — the only paper here with a decoding analysis. |
| 3 | `krv8mTKTUHSp` | 32682098 | *Neural responses to negative facial emotions: sex differences in the correlates of individual anger and fear traits* — NeuroImage 2020 | 970 subjects from the **Human Connectome Project**: the only `external_datasets` case. Sex × condition crossed, trait scores as continuous predictors, and an explicit **mediation** model. |
| 4 | `eaEGQiVtDp9e` | 37501727 | *Resting-state fMRI reveals brain remodeling after Tuina therapy in neuropathic pain model* — Front Mol Neurosci 2023 | **Rats.** The only non-human study, so the only test of `Species` being anything but `human` — with a real intervention arm and repeated timepoints on top. |
| 5 | `kzMj26hGWacQ` | 26793436 | *Abnormalities in large scale functional networks in unmedicated patients with schizophrenia and effects of risperidone* — NeuroImage Clin 2015 | A **pharmacological** intervention with baseline and week-6 scans. `Arm.arm_kind=pharmacological` with a named agent, `medication_status` changing across timepoints, and network-level connectivity. |
| 6 | `xevP8UDRAVh9` | 24151470 | *Association of frontal gray matter volume and cerebral perfusion in heroin addiction: a multimodal neuroimaging study* — Front Psychiatry 2013 | **Neither measure is BOLD**: ASL perfusion (`MeasureFamily=perfusion`) correlated against VBM (`structural_morphometry`), within-subject heroin versus placebo. Two `Acquisition` subclasses and a masked ROI whose provenance matters. |
| 7 | `7HPLh5nJzmP5` | 35537216 | *Modulation of DLPFC functional connectivity after intermittent theta-burst stimulation in depression: combining fNIRS and fMRI* — NeuroImage Clin 2022 | **fNIRS and fMRI on the same people**, which is the `FNIRS` acquisition subclass's only outing here, plus a randomized stimulation arm and pre/post timepoints. |
| 8 | `QQCjAAT6SwwQ` | 35863180 | *Sleep discrepancy is associated with alterations in the salience network in patients with insomnia disorder: an EEG-fMRI study* — NeuroImage Clin 2022 | **Simultaneous EEG-fMRI**, and a group × sleep-stage design where the stage factor has four levels — the `FactorLevel` / `Cell.direction` machinery with more than two cells to get right. |
| 9 | `aVGe9BmFTMDR` | 33866020 | *Targeting location relates to treatment response in active but not sham rTMS stimulation* — Brain Stimulation 2021 | A randomized **active-versus-sham** trial: `Allocation=randomized`, `ArmKind` both `stimulation` and `sham`, and a title that is itself an interaction claim. |
| 10 | `rxaz3qhEmJhx` | 34573260 | *Epigenetic mediation of AKT1 rs1130233's effect on Δ9-THC-induced medial temporal function during fear processing* — bioRxiv 2021 | **Randomized, double-blind, placebo-controlled crossover** drug challenge, moderated by genotype and mediated by methylation. The hardest design in the set: `AssignmentStructure=crossover`, `Blinding=double_blind`, `Mediation`, and continuous genetic predictors all at once. |

## Axis coverage

`X` = the model screen judged the axis present from title, keywords and abstract.

| id | clin | med | intv | long | fact | rest | mmod | ¬bold | mvpa | roi | cont | infer | medi | ext | spec |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `TgcHKMRfrVog` | X | X | X | X | · | X | · | · | · | X | X | X | · | · | · |
| `JzsUUQbDr2bm` | X | X | · | · | · | X | X | X | **X** | · | · | · | · | · | · |
| `krv8mTKTUHSp` | · | · | · | · | X | · | · | · | · | · | X | X | **X** | **X** | · |
| `eaEGQiVtDp9e` | · | · | X | X | · | X | · | · | · | · | X | · | · | · | **X** |
| `kzMj26hGWacQ` | X | X | X | X | · | X | · | · | · | X | X | X | · | · | · |
| `xevP8UDRAVh9` | X | X | X | X | · | · | X | X | · | X | X | · | · | · | · |
| `7HPLh5nJzmP5` | X | · | X | X | · | X | X | X | · | X | X | · | · | · | · |
| `QQCjAAT6SwwQ` | X | · | · | · | X | X | X | · | · | X | X | X | · | · | · |
| `aVGe9BmFTMDR` | X | · | X | · | X | X | X | · | · | X | · | X | · | · | · |
| `rxaz3qhEmJhx` | · | X | X | X | X | · | · | · | · | · | X | · | **X** | · | · |
| **papers** | 7 | 5 | 7 | 6 | 4 | 7 | 5 | 3 | **1** | 6 | 8 | 5 | **2** | **1** | **1** |

**15 of 15 axes covered.** Three rest on a single paper — `multivariate` (2),
`external` (3), `species` (4) — and one more on two. That is a property of the corpus,
not of the screen: across the 221 papers the model screened, only 45 had a multivariate
analysis, 16 an external dataset and 11 a non-human species, and most of those failed the
tractability filter. **If any of those three papers has to be dropped, the axis goes with
it.**

Not represented at all, because nothing in the corpus screened for them: PET/molecular
imaging as a paper's primary measure, and `latent_decomposition` (ICA) as the headline
analysis rather than a preprocessing step.

## What stage 1 found, against the parse already in the pond

`review/parse_tables.py` re-parses each coordinate table with Luna at low effort and
diffs against `processed/pubget/analyses.jsonl`. Per-paper detail is in
`data/texts/<id>/stage1/diff-vs-pond.md`.

| id | fresh | pond | |
|---|---|---|---|
| `krv8mTKTUHSp`, `aVGe9BmFTMDR` | 2 | 2 | identical |
| `eaEGQiVtDp9e` | 8 | 8 | identical |
| `TgcHKMRfrVog` | 9 | 6 | fresh keeps the design in the name — `CBT change: rsFC with aSCC, pre > post` where the pond has `rsFC with aSCC` three times over |
| `QQCjAAT6SwwQ` | 7 | 4 | fresh recovers **22 coordinates against the pond's 7** |
| `JzsUUQbDr2bm` | 17 | 15 | |
| `xevP8UDRAVh9` | 4 | 3 | |
| `7HPLh5nJzmP5` | 4 | 2 | |
| `kzMj26hGWacQ` | 4 | 5 | **the one regression**: the pond has a `Default mode network` analysis fresh does not, though all 6 coordinates are still accounted for |
| `rxaz3qhEmJhx` | 4 | **27** | the pond made every anatomical *row* an analysis — `Inferior Frontal Gyrus`, `Cuneus`, … — and the table caption a 28th. Fresh groups the same 98 coordinates into the 4 contrasts the paper reports |

Fresh is better on eight, identical on three, worse on one. The `rxaz3qhEmJhx` case is
exactly the `over_split` verdict the contrast project exists to collect, arriving from the
corpus rather than from the model — which is worth knowing before anyone treats
`analyses.jsonl` as ground truth.

## What the extraction produced

Luna at low reasoning effort, all five stages, `2026-08-11`. All ten records pass
`validate_record.py`: structure, required slots, ranges, vocabularies, evidence
invariants, and `text == source[start_char:end_char]` on every span.

| id | fields | filled | spans | resolved | tasks |
|---|---:|---:|---:|---:|---:|
| `TgcHKMRfrVog` | 313 | 96% | 238 | 97% | 224 |
| `JzsUUQbDr2bm` | 549 | 93% | 494 | 94% | 384 |
| `krv8mTKTUHSp` | 242 | 68% | 152 | 92% | 192 |
| `eaEGQiVtDp9e` | 419 | 76% | 251 | 97% | 357 |
| `kzMj26hGWacQ` | 307 | 82% | 228 | 93% | 230 |
| `xevP8UDRAVh9` | 273 | 74% | 175 | 96% | 237 |
| `7HPLh5nJzmP5` | 211 | 92% | 159 | 94% | 164 |
| `QQCjAAT6SwwQ` | 570 | 78% | 353 | 97% | 374 |
| `aVGe9BmFTMDR` | 309 | 60% | 142 | 95% | 258 |
| `rxaz3qhEmJhx` | 257 | 81% | 187 | 98% | 210 |
| **total** | **3,450** | **81%** | **2,379** | **95%** | **2,630** |

Fill rate matches the three-paper baseline's 78–83%. **Span resolution does not: 95%
against its 76–81%**, and the likeliest reason is that the tables are now in the text —
a value read off a table row had nothing quotable to point at before.

`aVGe9BmFTMDR` is the low outlier at 60% filled, which is the paper doing the least
reporting rather than the extraction doing the least work: it is a four-page Brain
Stimulation letter.

### The 54 errors before the repairs

Every one was a shape error — the model getting an `ExtractedValue`'s form wrong — and
not one was a wrong value:

| cause | errors | |
|---|---:|---|
| collapsed wrapper | 36 | the value written into the status slot: `"extraction_status": 0.05` |
| evidence contradicting its field | 14 | an `extracted` field claiming `evidence.status: not_applicable` |
| `acquisition_type` missing | 16* | not a model error — the schema says the *builder* derives it |
| `terms` as a wrapper | 2 | a nested record list has no `not_reported` form |

\* the 16 undeclared-attribute errors collapse to 4 omissions, one per acquisition.

All four are now repaired deterministically in `build_record.py` and reported per paper,
so a rebuild fixed them for free — the payloads were already on disk and no stage was
re-prompted. One of them, the collapsed wrapper, had also blocked `xevP8UDRAVh9` from
exporting at all: `ls.py`'s task contract requires `llm_status` to be a string, and a
float in the status slot is not one.

## A defect this set exposed

Five of the ten — `JzsUUQbDr2bm`, `krv8mTKTUHSp`, `kzMj26hGWacQ`, `aVGe9BmFTMDR`,
`rxaz3qhEmJhx` — first built with **no tables in the text at all**, the `tables` variant
coming out byte-identical to `plain`. `text_extraction.xsl` only walks `/article/body`,
and JATS puts a floated table under `/article/floats-group`, where it is never visited
and gets no placeholder. Nothing downstream could tell that from a paper with no tables.

Fixed in `build_text.py` (see DEPLOYMENT.md §4); all 36 tables across the ten are now in
the text, and the per-study build line reports parsed/inline/floated so a recurrence is
visible rather than silent. This is the single best argument for the set: it broke the
pipeline in a way three clean papers could not.
