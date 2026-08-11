#!/usr/bin/env python3
"""The schema, and the two modules needed to read a record against it.

`study-schema` is a submodule, not a copy, and the interface to it is deliberately
narrow -- the schema, and nothing that is merely code this layer happens to share:

    neuroimaging-study-extraction.yaml   what a record is
    storage-parameter-priorities.yaml    which of its fields matter most, which is
                                         what a descriptor is built from
    schema_utils                         reads those files: which slot is a wrapped
                                         value, a cross-reference, a nested object
    text_index                           the canonical normalization, the sha256
                                         that `ExtractionMetadata.source_text_hash`
                                         *is*, and the section index

The last two are here rather than vendored because they are not shared utilities:
they define the schema. `source_text_hash` and `EvidenceSpan.start_char` have no
meaning apart from the normalization `text_index` performs, so a second copy of it
would be a second definition of a schema field.

Everything else this layer once imported now lives here. `tables.py` is the review
grid -- parsing a coordinate table, attributing each row to an analysis, rendering
it -- and the schema repo keeps only the parser half its text builder needs. The
one thing wanted from `spans` was a twelve-line offset check, which is
`staging.verify`.

The dependency runs one way: the schema repo knows nothing about Label Studio, so
it can be checked out and used without this repo at all.

Importing this module is what puts the submodule on `sys.path`. One file knows the
layout; if the directory is ever renamed, this is the only place that changes.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

#: The submodule checkout. `git submodule update --init` fills it.
SUBMODULE = ROOT / "study-schema"

#: Where `text_index` and the committed example records live inside it. Still
#: called `review/` on that side for historical reasons; nothing here depends on
#: the name beyond this line.
PIPELINE = SUBMODULE / "review"

EXTRACTION_SCHEMA = SUBMODULE / "neuroimaging-study-extraction.yaml"
PRIORITIES = SUBMODULE / "storage-parameter-priorities.yaml"

#: The three baseline records the schema repo commits as worked examples. Test
#: fixtures, and nothing else: they are checked in there precisely so a downstream
#: consumer can prove itself against a record it did not invent. Production input
#: comes from `data/records`, not from here.
EXAMPLES = PIPELINE / "examples"

_MISSING = """the study-schema submodule is empty at {path}.

    git submodule update --init

is what fills it. This layer reads the extraction schema, the priority inventory,
and the two modules that define what a record means -- schema_utils and
text_index -- from there."""


def require() -> Path:
    """Put the submodule on `sys.path` and say something useful if it is not there."""

    if not EXTRACTION_SCHEMA.is_file() or not (PIPELINE / "text_index.py").is_file():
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
