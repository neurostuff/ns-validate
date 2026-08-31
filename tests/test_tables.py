"""Coordinate tables: parsed into rows, attributed to analyses, rendered as a grid.

Anchored on the three papers under `data/texts/` rather than on invented fixtures,
because every defect these guard against was found by running the code over real
tables and none of them would have occurred to me otherwise.

The parser half of `tables.py` is shared with the schema repo, which uses it to
inline a table into the paper text; the attribution and rendering halves are only
ever used here, which is why the module lives on this side.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import upstream  # noqa: E402  (puts the schema submodule on sys.path)

import tables  # noqa: E402

#: Gitignored bulk source material, re-syncable per deploy/RUNBOOK.md, so the
#: corpus-gated tests below skip on a fresh clone by design.
#:
#: Nothing here names a paper: a named one goes stale on the next sync and the guard
#: then skips forever without failing. The corpus is discovered, and a test needing a
#: table of a particular shape searches for it (`_first_table_where`).
TEXTS = ROOT / "data" / "texts"
RECORDS = ROOT / "data" / "records"


def _corpus_tables() -> list[tuple[str, str]]:
    """Every (paper, table_id) the synced corpus has a stage-1 parse for."""

    found: list[tuple[str, str]] = []
    if not TEXTS.is_dir():
        return found
    for paper in sorted(path.name for path in TEXTS.iterdir() if path.is_dir()):
        stage1 = TEXTS / paper / "stage1" / "analyses.json"
        if not stage1.is_file():
            continue
        parsed = tables.load_stage1(stage1)
        found += [(paper, table_id) for table_id in sorted(tables.read_manifest(TEXTS / paper))
                  if parsed.get(table_id)]
    return found


CORPUS = _corpus_tables()
CORPUS_IDS = [f"{paper}/{table_id}" for paper, table_id in CORPUS]
CORPUS_PAPERS = sorted({paper for paper, _ in CORPUS})

requires_tables = pytest.mark.skipif(
    not CORPUS, reason=f"no synced pubget tables with a stage-1 parse under {TEXTS}"
)


def _table_fixture(paper: str, table_id: str):
    """(table, parsed analyses) for one paper's table, straight off disk."""

    root = TEXTS / paper
    manifest = tables.read_manifest(root)
    record = manifest[table_id]
    table = tables.read_table(
        root / "source" / "pubget",
        record["data_file"],
        label=record["table_label"],
        caption=record["caption"],
    )
    parsed = tables.load_stage1(root / "stage1" / "analyses.json")
    return table, parsed.get(table_id, [])


def _data_rows(table) -> int:
    """Rows that report a coordinate, which is not the same as rows the parser typed `data`.

    `tables._is_heading` recognises a third heading shape `table_parse` deliberately does
    not -- a block heading carrying a statistic symbol, `Encoding | | | | | | r`. It cannot
    be promoted upstream without changing the rendered markdown and so every record's
    `source_text_hash`, which means attribution knows about rows the parse does not, and a
    count of "rows an analysis could own" has to use attribution's notion.
    """

    return sum(1 for row in table["body"]
               if row["type"] == "data" and not tables._is_heading(row, table))


def _points(analyses) -> int:
    return sum(len(analysis.get("points") or []) for analysis in analyses)


def _sections(table) -> list[str]:
    return [row["text"] for row in table["body"] if row["type"] == "section"]


def _first_table_where(predicate):
    """`(label, table, analyses)` for the first corpus table satisfying `predicate`.

    Several tests below need a table of a particular shape -- headings that name
    contrasts, one peak under two of them, an ambiguity surviving a dropped point.
    Stating that as a predicate makes the premise executable rather than a docstring
    claim, and a premise no table meets skips saying so instead of passing vacuously.
    The label is returned only so a failure names its table.
    """

    for paper, table_id in CORPUS:
        table, analyses = _table_fixture(paper, table_id)
        if predicate(table, analyses):
            return f"{paper}/{table_id}", table, analyses
    return None, None, None
@requires_tables
@pytest.mark.parametrize("paper,table_id", CORPUS, ids=CORPUS_IDS)
def test_the_strict_match_never_claims_more_than_the_fallback(paper, table_id) -> None:
    """Restricting the comparison to the x/y/z columns may never claim more rows than
    comparing against the whole row does. What it buys is a well-defined answer when a
    coordinate value also appears in a cluster-size or statistic column (the next test);
    finding matches the looser rule missed would mean it was no restriction at all.
    """

    table, analyses = _table_fixture(paper, table_id)
    if table["axis_cols"] is None:
        pytest.skip("the header names no axes, so there is no strict rule to compare")
    strict = sum(len(tables.match_rows(table, a["points"])) for a in analyses)
    loose = sum(
        len(tables.match_rows({**table, "axis_cols": None}, a["points"]))
        for a in analyses
    )
    assert strict <= loose


def test_a_coordinate_repeated_in_a_cluster_column_does_not_match() -> None:
    """The case the axis columns exist for, absent from the three papers on disk.

    Row two's cluster size and t value happen to be 10 and 20, and its z is 30, so the
    row contains the whole triple -- but not in the coordinate columns, and it is not
    this analysis's peak.
    """

    table = {
        "width": 6,
        "header": [[{"text": t, "span": 1} for t in ("region", "k", "t", "x", "y", "z")]],
        "body": [
            {"type": "data", "cells": ["hit", "5", "3", "10", "20", "30"]},
            {"type": "data", "cells": ["miss", "10", "20", "1", "2", "30"]},
        ],
        "axis_cols": [3, 4, 5],
        "coord_cols": [3, 4, 5],
    }
    points = [{"coordinates": [10, 20, 30]}]
    assert tables.match_rows(table, points) == [0]
    assert tables.match_rows({**table, "axis_cols": None}, points) == [0, 1]


@requires_tables
def test_the_same_peak_in_two_blocks_is_settled_by_the_section_heading() -> None:
    """A peak reported under two contrasts ties on coordinates alone, and the section
    heading is what resolves it.

    Raw matching handing one row to two analyses is correct -- the coordinates really
    do appear twice. The table names each contrast in a heading, so the ambiguity is
    only in the matcher's view of it, and `attribute_rows` must come out with each
    analysis holding exactly the rows of its own block.
    """

    def ties_across_blocks(table, analyses) -> bool:
        if len(analyses) < 2 or not _sections(table):
            return False
        raw = [set(tables.match_rows(table, a["points"])) for a in analyses]
        return any(raw[i] & raw[j] for i in range(len(raw)) for j in range(i + 1, len(raw)))

    label, table, analyses = _first_table_where(ties_across_blocks)
    if label is None:
        pytest.skip("no corpus table reports one peak under two contrasts")

    owner, contested = tables.attribute_rows(table, analyses)
    assert not contested, label
    for position, analysis in enumerate(analyses):
        mine = sum(1 for holder in owner.values() if holder == position)
        assert mine == len(analysis.get("points") or []), f"{label} analysis {position}"


@requires_tables
@pytest.mark.parametrize("paper,table_id", CORPUS, ids=CORPUS_IDS)
def test_the_parse_partitions_exactly_the_tables_its_points_account_for(
    paper: str, table_id: str
) -> None:
    """The parser hands each analysis a run of consecutive rows, so where its points
    account for every data row nothing is ambiguous and every row is assigned.
    Coordinate matching discarded that and asked "which analyses report this triple?",
    which on a paper reporting one peak under several contrasts answers "several".

    The precondition is what makes this checkable over the whole corpus rather than a
    hand-picked list of tables that happen to attribute cleanly. Where the points do
    *not* account for every row, the ordering must decline instead of guessing -- the
    other half, and the one that goes untested if only clean tables are named.

    Note what is *not* asserted: that every analysis owns a row. A contrast reporting
    "no significant clusters" owns none and is right to, so the check is each
    analysis's row count against its own point count.
    """

    table, analyses = _table_fixture(paper, table_id)
    owner, contested = tables.attribute_rows(table, analyses)

    if _points(analyses) != _data_rows(table):
        assert tables.sequential_partition(table, analyses) is None, (
            "the points do not account for every data row, so the ordering cannot be "
            "confirmed and must decline rather than assign"
        )
        return

    assert contested == {}, "the parse partitions this table; nothing should be contested"
    assert len(owner) == _data_rows(table)
    for position, analysis in enumerate(analyses):
        mine = [row for row, holder in owner.items() if holder == position]
        assert len(mine) == len(analysis.get("points") or [])


def _lame(analyses):
    """`analyses` with one point dropped, so the counts no longer reconcile -- the
    condition under which `sequential_partition` declines and matching takes over.
    """

    lame = [dict(analysis) for analysis in analyses]
    lame[0] = {**lame[0], "points": (lame[0].get("points") or [])[1:]}
    return lame


@requires_tables
def test_a_repeated_peak_is_reported_contested_rather_than_guessed() -> None:
    """The fallback's guarantee, which still has to hold when the ordering cannot.

    When the parse cannot be checked against the rows the ambiguity is real, and
    handing each row to whichever analysis matched first would hide a `wrong_rows`
    finding behind a confident colour. The fixture is any table where dropping a point
    leaves a genuine tie, since what is under test is the fallback and not the paper.
    """

    def ties_once_lamed(table, analyses) -> bool:
        if len(analyses) < 2 or not (analyses[0].get("points") or []):
            return False
        lame = _lame(analyses)
        if tables.sequential_partition(table, lame) is not None:
            return False
        return bool(tables.attribute_rows(table, lame)[1])

    label, table, analyses = _first_table_where(ties_once_lamed)
    if label is None:
        pytest.skip("no corpus table leaves a genuine tie when a point is dropped")

    lame = _lame(analyses)
    assert tables.sequential_partition(table, lame) is None

    owner, contested = tables.attribute_rows(table, lame)
    assert contested, f"{label}: ambiguity was resolved by guessing"
    assert not set(owner) & set(contested)

    markup = tables.render_table_html(table, owner=owner, contested=contested)
    assert f"claimed by more than one — {len(contested)}" in markup


def test_a_section_block_settles_its_own_contested_rows() -> None:
    """A table that names the contrast in a heading has already said whose block it is."""

    table = {
        "width": 4,
        "body": [
            {"type": "section", "text": "A > B"},
            {"type": "data", "cells": ["r1", "1", "2", "3"]},
            {"type": "data", "cells": ["r2", "4", "5", "6"]},
            {"type": "section", "text": "B > A"},
            {"type": "data", "cells": ["r3", "7", "8", "9"]},
        ],
        "axis_cols": [1, 2, 3],
        "coord_cols": [1, 2, 3],
        "header": [[{"text": "region", "span": 1}, {"text": "x", "span": 1},
                    {"text": "y", "span": 1}, {"text": "z", "span": 1}]],
    }
    analyses = [
        {"points": [{"coordinates": [1, 2, 3]}, {"coordinates": [4, 5, 6]}]},
        {"points": [{"coordinates": [4, 5, 6]}, {"coordinates": [7, 8, 9]}]},
    ]
    owner, contested = tables.attribute_rows(table, analyses)
    assert owner == {1: 0, 2: 0, 4: 1}
    assert not contested


# -- joining a parsed analysis to an encoded one ----------------------------


def test_name_score_refuses_a_reversed_contrast() -> None:
    assert tables.name_score("HC > MDD", "MDD > HC") < 0.5
    assert tables.name_score("CS+ > CS-", "CS- > CS+") < 0.5
    assert tables.name_score("CS+ > CS-", "CS+ vs CS-") >= 0.5
    assert tables.name_score("Left IFG activation", "Right IFG activation") < 0.5


def test_a_reversal_survives_tokens_shared_by_both_right_hand_sides() -> None:
    """Raw intersection counts miss the reversal these two names differ by.

    "downward" and "t-test" sit on the right of both, giving straight=2 and crossed=2,
    so the pair scored a perfect 1.00 and the two analyses swapped their rows. Scoring
    each side by Jaccard lets the short distinguishing side count for as much as the
    long shared one.
    """

    a = "Averted > Direct & Downward (T-test)"
    b = "Direct > Averted & Downward (T-test)"
    assert tables.name_score(a, b) < 0.5
    assert tables.name_score(a, a) == 1.0


def test_name_overlap_separates_a_subset_from_an_identity() -> None:
    """`name_score` divides by the smaller token set, so a subset scores a perfect 1.0.

    All three of this paper's contrasts then tie against "Proverbs > Literal sentences",
    and breaking the tie by name ordering rotated the assignment by one -- giving every
    analysis its neighbour's rows, with a 1.00 score to vouch for it.
    """

    whole = "Proverbs > Literal sentences"
    for other in ("Opaque proverbs > Literal sentences", "Transparent proverbs > Literal sentences"):
        assert tables.name_score(whole, other) == 1.0
        assert tables.name_overlap(whole, other) < 1.0
    assert tables.name_overlap(whole, whole) == 1.0


@requires_tables
@pytest.mark.parametrize("paper", CORPUS_PAPERS)
def test_a_link_stays_inside_the_table_the_record_declared(paper) -> None:
    """Three things the join owes: a link never leaves the table the record declared, a
    perfect score means the names really were identical, and a name left unlinked was
    not there to link.

    Deliberately not that the join is the *identity* or *total*. Neither holds of a
    fuzzy matcher meeting real records -- `rxaz3qhEmJhx` names three of its four
    analyses with a truncated table caption, one of which still links correctly on
    content overlap while the rest do not link at all. Both are defects in that record,
    and asserting them here would report them as failures of this code.
    """

    root = TEXTS / paper
    record_path = RECORDS / f"{paper}.extraction.json"
    if not record_path.is_file():
        pytest.skip(f"no extraction record for {paper}")

    parsed = tables.load_stage1(root / "stage1" / "analyses.json")
    table_map = json.loads((root / "stage1" / "table-map.json").read_text("utf-8"))
    body = json.loads(record_path.read_text("utf-8"))
    record = {}
    for analysis in body.get("analyses") or []:
        name = analysis.get("name")
        name = name.get("value") if isinstance(name, dict) else name
        record[analysis["local_id"]] = (name or "", analysis.get("tables") or [])

    links = tables.link_analyses(record, parsed, table_map)

    for local_id, (table_id, position, score) in links.matched.items():
        declared = record[local_id][1]
        assert table_map.get(table_id) in declared, (
            f"{local_id} declares {declared} but was linked to a parse under "
            f"{table_id} ({table_map.get(table_id)})"
        )
        # `name_score` alone cannot carry this: it divides by the *smaller* token set on
        # purpose, so a short parse name that is a strict subset of a long record name
        # scores a perfect 1.00 -- which is how `YwwKWoEFwY3G` matched three parses named
        # `Encoding`, `Maintenance` and `Retrieval` against five band-split records. What
        # separates a subset from an identity is `name_overlap`, the Jaccard, which is why
        # `tasks.WEAK_OVERLAP` gates the reviewer's caution on it as well as on the score.
        parsed_name = parsed[table_id][position]["name"]
        # Identity on the *tokens the scorers compare*, not on the raw strings. `qkRhySdfcWYH`
        # records "The effect of BMI on ..." against a parse named "Effect of BMI on ...":
        # both scores are 1.0 because `_tokens` drops the article, and they are the same
        # analysis. Comparing raw strings here would make the two halves of this equivalence
        # use different notions of "the same name", and fail on a leading "The".
        identical = tables._tokens(record[local_id][0]) == tables._tokens(parsed_name)
        agreed = score == 1 and tables.name_overlap(record[local_id][0], parsed_name) == 1
        assert agreed == identical, (
            f"{local_id} scored {score} against {parsed_name!r}: a perfect score and a "
            "perfect overlap together have to mean the names agreed, and agreement has to "
            "score perfectly on both"
        )

    reachable = {
        name.strip()
        for table_id, declared in table_map.items()
        for name in (entry["name"] for entry in parsed.get(table_id) or [])
        if declared
    }
    for local_id in links.unmatched_records:
        assert record[local_id][0].strip() not in reachable, (
            f"{local_id} names a parse the matcher left unlinked"
        )


def test_linking_never_gives_one_parse_to_two_records() -> None:
    """Two encodings off one parse is the over-split finding, not a tie to be split."""

    parsed = {"t1": [{"name": "A > B", "points": []}]}
    record = {"ana_1": ("A > B", ["tbl1"]), "ana_2": ("A > B", ["tbl1"])}
    links = tables.link_analyses(record, parsed, {"t1": "tbl1"})
    assert len(links.matched) == 1
    assert len(links.unmatched_records) == 1


# -- the rendered markup ----------------------------------------------------


@requires_tables
def test_rendered_table_escapes_the_paper_own_contrast_names() -> None:
    """A contrast named in a section heading contains a ">", which is markup unescaped."""

    label, table, analyses = _first_table_where(
        lambda t, _a: bool(_sections(t)) and all(">" in text for text in _sections(t))
    )
    if label is None:
        pytest.skip("no corpus table names its contrasts in section headings")

    owner, contested = tables.attribute_rows(table, analyses)
    markup = tables.render_table_html(table, owner=owner, contested=contested)
    # The publisher may set these names with non-breaking spaces around the ">", so the
    # assertion reads the paper's own bytes rather than a retyped guess -- a literal
    # typed here would carry ordinary spaces and pass or fail for the wrong reason.
    for text in _sections(table):
        assert text.replace(">", "&gt;") in markup, label
        assert text not in markup, f"{label}: the raw name reached the markup unescaped"
    assert "<script" not in markup.lower()


@requires_tables
def test_rendered_table_carries_a_gutter_and_one_class_per_analysis() -> None:
    label, table, analyses = _first_table_where(
        lambda t, a: len(a) > 1 and bool(_sections(t))
    )
    if label is None:
        pytest.skip("no corpus table has section headings over several analyses")

    owner, contested = tables.attribute_rows(table, analyses)
    markup = tables.render_table_html(table, owner=owner, contested=contested,
                                      tints=len(analyses))
    for position in sorted(set(owner.values())):
        assert f'class="ns-a{position}"' in markup, label
    assert markup.count('class="ns-gut"') == _data_rows(table)
    assert f'colspan="{table["width"] + 1}"' in markup, "section rows must span the gutter too"


@requires_tables
def test_contrast_mode_marks_only_its_own_rows() -> None:
    label, table, analyses = _first_table_where(
        lambda t, a: len(a) > 1 and bool(tables.match_rows(t, a[1]["points"]))
    )
    if label is None:
        pytest.skip("no corpus table has a second analysis matching any row")

    rows = tables.match_rows(table, analyses[1]["points"])
    markup = tables.render_table_html(table, highlight=rows)
    assert rows
    assert markup.count("ns-hit") == len(rows), label


def test_a_table_that_cannot_be_read_still_renders_a_string() -> None:
    """Label Studio types this key as HyperText and admits only str, on import and on
    the PATCH the task sync issues -- so None or "" would fail the task, not the cell."""

    markup = tables.render_table_html(None, missing="tbl9")
    assert isinstance(markup, str) and markup
    assert "tbl9" in markup

# -- one encoding per view --------------------------------------------------

_GRID = {
    "label": "Table 1", "caption": "Peaks.", "width": 2,
    "header": [[{"text": "x", "span": 1}, {"text": "y", "span": 1}]],
    "body": [
        {"type": "data", "cells": ["1", "2"]},
        {"type": "data", "cells": ["3", "4"]},
        {"type": "data", "cells": ["5", "6"]},
    ],
    "coord_cols": [0, 1], "axis_cols": None,
}


def _gutters(markup: str) -> list[str]:
    return re.findall(r'<td class="ns-gut">([^<]*)</td>', markup)


def test_a_contrast_view_never_shows_another_analysis_ordinal() -> None:
    """The complaint this fixes: green checkmarks beside red rows reading "1,4".

    A contrast task asks one binary question about one analysis and shows no
    numbered sibling list, so an ordinal names something the reviewer has no key
    for. Marks are ✓ / ? / blank and nothing else.
    """

    markup = tables.render_table_html(_GRID, highlight=[0], contested={1: [0, 3]})

    assert _gutters(markup) == ["✓", "?", ""]
    assert "1,4" not in markup and "ns-a0" not in markup


def test_a_table_view_numbers_its_rows_because_the_list_below_is_numbered() -> None:
    """The ordinals are the join between the grid and the sibling list under it."""

    markup = tables.render_table_html(_GRID, owner={0: 0, 2: 3}, contested={1: [0, 3]})

    assert _gutters(markup) == ["1", "1,4", "4"]


def test_a_row_that_is_both_this_analysis_and_contested_reads_as_this_analysis() -> None:
    """It is a settled question for a task with no control for reopening it.

    Marking it contested asked the contrast reviewer to adjudicate a split from a
    form whose only question is whether the record matches the paper.
    """

    markup = tables.render_table_html(_GRID, highlight=[1], contested={1: [0, 2]})

    assert _gutters(markup) == ["", "✓", ""]
    assert "ns-maybe" not in markup


def test_the_legend_names_only_the_marks_the_table_actually_uses() -> None:
    """Raising the idea of contested rows on a table that has none is noise."""

    clean = tables.render_table_html(_GRID, highlight=[0])
    assert "this analysis" in clean
    assert "may be this analysis" not in clean

    mixed = tables.render_table_html(_GRID, highlight=[0], contested={1: [0, 2]})
    assert "may be this analysis" in mixed


def test_the_legend_precedes_the_grid_it_explains() -> None:
    """Under a 77-row table is after the point at which the key was needed."""

    markup = tables.render_table_html(_GRID, highlight=[0], note="n")

    assert markup.index("ns-tbl-key") < markup.index("ns-table")
    assert markup.index("ns-table") < markup.index("ns-tbl-note")



# -- the sequential partition declines rather than guesses -------------------

def _ordered_grid(rows: list[tuple[float, float, float]]) -> dict:
    return {
        "label": "Table 1", "caption": "", "width": 4,
        "header": [[{"text": h, "span": 1} for h in ("region", "x", "y", "z")]],
        "body": [
            {"type": "data", "cells": ["r", str(x), str(y), str(z)]} for x, y, z in rows
        ],
        "coord_cols": [1, 2, 3], "axis_cols": [1, 2, 3],
    }


def _pts(*triples) -> dict:
    return {"points": [{"coordinates": list(t)} for t in triples]}


def test_the_ordering_is_confirmed_against_the_coordinates_not_assumed() -> None:
    """A run of rows is only handed over when the rows say the same thing.

    Without the check this would be an ordering imposed on the table rather than read
    from it, and a parser that dropped or reordered a row would silently relabel every
    row after it -- worse than the contested marks it replaces, because it looks certain.
    """

    table = _ordered_grid([(1, 1, 1), (2, 2, 2), (3, 3, 3), (4, 4, 4)])
    agreeing = [_pts((1, 1, 1), (2, 2, 2)), _pts((3, 3, 3), (4, 4, 4))]
    assert tables.sequential_partition(table, agreeing) == {0: 0, 1: 0, 2: 1, 3: 1}

    # Same counts, but the third row disagrees with the point the sequence predicts.
    disagreeing = [_pts((1, 1, 1), (2, 2, 2)), _pts((9, 9, 9), (4, 4, 4))]
    assert tables.sequential_partition(table, disagreeing) is None


def test_the_ordering_declines_when_the_points_do_not_account_for_every_row() -> None:
    """A parser miss is a finding. Spreading the remaining points over the rows would
    relabel real ones to hide it."""

    table = _ordered_grid([(1, 1, 1), (2, 2, 2), (3, 3, 3)])
    assert tables.sequential_partition(table, [_pts((1, 1, 1), (2, 2, 2))]) is None
    assert tables.sequential_partition(
        table, [_pts((1, 1, 1), (2, 2, 2), (3, 3, 3), (4, 4, 4))]
    ) is None


def test_the_ordering_declines_when_the_header_names_no_axes() -> None:
    """With no x/y/z columns there is nothing to confirm the ordering against."""

    table = _ordered_grid([(1, 1, 1), (2, 2, 2)])
    table["axis_cols"] = None
    assert tables.sequential_partition(table, [_pts((1, 1, 1), (2, 2, 2))]) is None


def test_a_section_row_is_not_counted_as_a_data_row_by_the_ordering() -> None:
    """Section headings interleave with data; counting them would shift every analysis."""

    table = _ordered_grid([(1, 1, 1), (2, 2, 2)])
    table["body"].insert(1, {"type": "section", "text": "A > B"})
    owner = tables.sequential_partition(table, [_pts((1, 1, 1)), _pts((2, 2, 2))])
    assert owner == {0: 0, 2: 1}




# -- the coordinate columns, over the whole corpus --------------------------


@requires_tables
@pytest.mark.parametrize("paper,table_id", CORPUS, ids=CORPUS_IDS)
def test_no_coordinate_table_leaves_its_coordinates_unlocatable(paper, table_id) -> None:
    """Every table stage 1 found coordinates in must say where they are.

    Not a style point. Where neither `axis_cols` nor `axis_cell` is set, `match_rows` falls
    back to comparing any number in the row against the point's three -- the path its own
    docstring calls over-attributing, and the one that left 13 of 15 rows on
    `SULKxviGFurw` Table 1 claimed by nobody. Eight of 37 coordinate tables failed this
    before the header shapes below were read: a merged colspan, a parenthesised axis
    letter, and one column holding the whole triple.
    """

    table, _ = _table_fixture(paper, table_id)
    assert tables.has_triple_source(table), (
        f"{paper}/{table_id} names neither three axis columns nor one triple column, so its "
        f"rows can only be guessed at; header was {[c['text'] for c in table['header'][-1]]}"
    )


@requires_tables
@pytest.mark.parametrize("paper,table_id", CORPUS, ids=CORPUS_IDS)
def test_the_columns_called_axes_hold_numbers(paper, table_id) -> None:
    """A header naming an axis in a column that does not hold one is worse than silence.

    `kzMj26hGWacQ` t0015 put `X Y Z` on the second level of a colspan and pandas
    left-aligned it, so the header claimed the axes were `Brain regions`, `Voxels in
    cluster` and `Hem.`. Row matching believed it, parsed region names as floats, and
    attributed zero of 34 rows -- confidently, with nothing on the face of it to say so.
    """

    table, _ = _table_fixture(paper, table_id)
    if not table["axis_cols"]:
        pytest.skip("no axis columns to confirm")
    rows = [row for row in table["body"] if row["type"] == "data"]
    assert any(tables._triple_of(row, table) is not None for row in rows), (
        f"{paper}/{table_id} names axis columns {table['axis_cols']} that no data row "
        "parses as three numbers"
    )


@requires_tables
@pytest.mark.parametrize("paper", CORPUS_PAPERS)
def test_the_built_text_still_hashes_to_what_every_record_claims(paper) -> None:
    """The guard that makes `table_parse` safe to touch at all.

    `markdown_table` output is inlined into `processed/local/text.tables.txt`, and that
    file's sha256 *is* the record's `source_text_hash`. Change how a row is classified or
    how many columns a table has and every span offset in every record built against it
    becomes a lie -- and `ls.py export` refuses to stage, which is the good outcome. This
    is why the third heading shape lives in `tables._is_heading` and not in `read_table`,
    and why a merged coordinate column is reported beside `axis_cols` rather than split
    into three.
    """

    record_path = RECORDS / f"{paper}.extraction.json"
    text_path = TEXTS / paper / "processed" / "local" / "text.tables.txt"
    if not record_path.is_file() or not text_path.is_file():
        pytest.skip(f"no record or built text for {paper}")
    declared = (json.loads(record_path.read_text("utf-8"))
                .get("extraction_metadata") or {}).get("source_text_hash")
    if not declared:
        pytest.skip(f"{paper} declares no source_text_hash")
    actual = hashlib.sha256(text_path.read_bytes()).hexdigest()
    assert declared.removeprefix("sha256:") == actual, (
        f"{paper}: the built text no longer hashes to what its record was extracted "
        "against, so every span offset in it is wrong"
    )


def test_a_sign_split_parse_is_linked_by_the_sign_its_cells_carry() -> None:
    """`Encoding (positive)` and `Encoding (negative)` are indistinguishable by name.

    A record analysis naming its contrast by frequency band scores identically against both,
    and the tie used to fall to whichever local_id sorted first -- which handed the positive
    theta rows to the alpha contrast on `YwwKWoEFwY3G`, and a reviewer shown two positive
    correlations signed the alpha contrast positive.
    """
    import tables

    record = {
        "a-alpha-encoding": ("Age correlation with alpha activity during encoding", ["tbl1"]),
        "a-theta-encoding": ("Age correlation with theta activity during encoding", ["tbl1"]),
    }
    parsed = {"t1": [
        {"name": "Encoding (positive)", "split_direction": "positive", "points": []},
        {"name": "Encoding (negative)", "split_direction": "negative", "points": []},
    ]}
    links = tables.link_analyses(
        record, parsed, {"t1": "tbl1"},
        directions={"a-alpha-encoding": {"negative"}, "a-theta-encoding": {"positive"}},
    )
    assert links.matched["a-alpha-encoding"][1] == 1, "alpha must take the negative split"
    assert links.matched["a-theta-encoding"][1] == 0, "theta must take the positive split"


def test_without_directions_the_sign_split_link_is_unchanged() -> None:
    """The tiebreak must not fire when there is nothing to break the tie with."""
    import tables

    record = {"a": ("Encoding", ["tbl1"])}
    parsed = {"t1": [{"name": "Encoding (positive)", "split_direction": "positive",
                      "points": []}]}
    assert tables.link_analyses(record, parsed, {"t1": "tbl1"}).matched["a"][1] == 0
