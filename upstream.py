#!/usr/bin/env python3
"""The schema repo, and everything this layer takes from it.

`study-schema` is a submodule, not a copy. It owns the extraction schema, the
priority inventory, and the three foundation modules that both sides need:

    spans        resolve a quote to `[start_char, end_char)` and verify it
    text_index   the canonical normalization, the sha256 every offset is measured
                 against, and the section index
    tables       parse a coordinate table, attribute each row to an analysis,
                 render the grid

The dependency runs one way. This repo reads the schema and the records built
against it; the schema repo knows nothing about Label Studio. That is what makes
the submodule direction right: everything the extraction pipeline needs lives on
its side, so it can be checked out and used without this repo at all.

Importing this module is what puts the submodule on `sys.path`, so a module
wanting `spans` imports `upstream` first. One file knows the layout; if the
directory is ever renamed, this is the only place that changes.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

#: The submodule checkout. `git submodule update --init` fills it.
SUBMODULE = ROOT / "study-schema"

#: Where the shared modules and the corpus live inside it. Still called `review/`
#: on that side for historical reasons; nothing here depends on the name beyond
#: this line.
PIPELINE = SUBMODULE / "review"

EXTRACTION_SCHEMA = SUBMODULE / "neuroimaging-study-extraction.yaml"
PRIORITIES = SUBMODULE / "storage-parameter-priorities.yaml"

#: Extraction records, one per paper. Committed on the schema side, because they
#: are small, versioned, and the thing the schema exists to produce.
RECORDS = PIPELINE / "examples"

#: The paper texts those records' offsets address. NOT on the schema side: they are
#: bulk source material, gitignored there, and this is the repo that serves them --
#: a deployment needs them on disk next to the thing that mounts them. Populate with
#:
#:     python study-schema/review/sync_texts.py  --out  data/texts
#:     python study-schema/review/build_text.py  --texts data/texts
TEXTS = ROOT / "data" / "texts"

_MISSING = """the study-schema submodule is empty at {path}.

    git submodule update --init

is what fills it. This layer reads the extraction schema, the priority inventory
and the spans/text_index/tables modules from there."""


def require() -> Path:
    """Put the submodule on `sys.path` and say something useful if it is not there."""

    if not EXTRACTION_SCHEMA.is_file() or not (PIPELINE / "spans.py").is_file():
        raise SystemExit(_MISSING.format(path=SUBMODULE))
    # Appended, never prepended. This repo's own modules have to win: the submodule
    # is a whole checkout, and a name it happens to share would otherwise shadow the
    # module actually being imported -- silently, and only for whoever has the
    # submodule at a commit where the collision exists.
    for path in (SUBMODULE, PIPELINE):
        entry = str(path)
        if entry not in sys.path:
            sys.path.append(entry)
    return SUBMODULE


require()
