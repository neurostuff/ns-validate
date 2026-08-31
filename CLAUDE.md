# ns-validate

## Where explanation goes

**Code and schemas say what. Markdown says why.**

- **Rationale, alternatives weighed, measurements, history** → a markdown file, linked from
  the code rather than restated in it. `docs/` for the review layer; `study-schema/*.md` for
  the schema — `representing-models.md` for how a reported result is encoded,
  `storage-schema-design-notes.md` for why the schema has the shape it has. Extraction,
  normalization and the benchmark are pondie's, and so are their docs.
- **A docstring or comment** carries the non-obvious constraint a reader needs *at that line*:
  why a guard exists, what breaks without it, which failure mode it prevents. A sentence or
  two. `check_crossings` in pondie's `validate_record.py` is about the ceiling.
- **Never** write what the old code did, how it was changed, or what a test used to assert.
  "It replaces a test that…", "Two assertions and not three", "This was pinned to X and
  rotted" — that is commit-message material, and `git log` already has it.
- **Reviewer- and user-facing strings** (validator warnings, skip reasons, task copy) are read
  every time the check fires. Name the defect and the fix; do not re-derive the schema rule.

### The schema is a special case

`neuroimaging-study-storage/*.yaml` `description:` fields are rendered into the extraction
prompt — pondie's `extract_record.py` tells the model that "the schema's own `description:`
fields are the extraction instructions". A description must therefore carry everything needed
to **decide the value**: the decision rule, the vocabulary boundary, the plausible wrong answer
and why it is wrong.

What it must not carry is why the schema is shaped this way, what the field replaced, or
measured comparisons against rejected alternatives. Those go in the design notes, linked —
`analysis_details.yaml` already does it: "See storage-schema-design-notes.md for the reasoning
behind this shape."

Descriptions are authored in **storage** and projected; edit storage and run
`python3 gen_extraction_schema.py`.

### The test

If cutting a sentence would make an extractor more likely to fill a field wrong, or a
maintainer more likely to delete a guard that matters, keep it. If it would only make someone
less curious about how the code got this way, move it to markdown.
