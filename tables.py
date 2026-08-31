"""Say which analysis each row of a coordinate table belongs to, and render the grid.

Analyses are read off tables, and no review task used to show a reviewer one. A
contrast task named its source in prose -- "reported in: Table 3" -- and asked whether
the record said what the paper said, without showing the object the record was read off.
This produces the missing artifact: the table as a grid, with each row attributed to the
analysis that claims it.

Parsing the table is not here. `table_parse` in the schema submodule does that, because
that repo needs it too -- it inlines each table into the paper text, without which a
reviewer cannot draw a span on a coordinate that is not in the document. The three names
it provides are re-exported below so a caller sees one module.

Ported from `analysis-schema/tools/build_review_app.py`, which built the same thing for a
standalone HTML reviewer, with one change that real data forced.

**The row match.** Upstream matched a row when its numbers *contained* the point's three
values anywhere, so cluster size, t and Brodmann-area columns produced false hits: on
`5Rw4BhGBShSR` Table 1 that is 107 claims over 77 rows. Matching only the columns headed
`x`/`y`/`z` fixes it, and resolving what remains inside section blocks leaves a clean
one-row-one-analysis attribution on five of the six real coordinate tables. The rows
still contested on the sixth are genuinely ambiguous -- seven analyses, no section rows,
the same peak repeated across contrasts -- so they are rendered as contested and counted,
never handed to the first claimant. Showing a wrong attribution confidently is worse than
showing none.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import upstream  # noqa: F401  (puts the schema submodule on sys.path)

# The parser, from the one repo that can hold it: the dependency runs this way only,
# so a module both sides need lives there and is imported here. Re-exported rather
# than wrapped -- `tasks.py` and the tests call `tables.read_table`, and which side of
# the boundary it came from is not their business.
from table_parse import (  # noqa: E402,F401
    TABLES_SUBDIR,
    TRIPLE_CELL,
    markdown_table,
    normalize_number,
    read_manifest,
    read_table,
)

#: How many row tints `render_table_html` cycles through, which is also how many
#: `.ns-aN` rules the review stylesheet has to write. The two were a hardcoded
#: `tints=4` against three rules once, so a fourth analysis was tinted with a class
#: nothing styled; a test asserts they agree.
TINTS = 3

NUMTOK = re.compile(r"[-−+]?\d+\.?\d*")

#: Cells are compared after this, because publishers use U+2212 MINUS SIGN for negative
#: coordinates and the parser emits ASCII. `table_parse.normalize_number` additionally
#: closes the gap a publisher leaves between a sign and its digits, which NUMTOK would
#: otherwise read as an unsigned number -- so the two are not interchangeable and the
#: parser's is the one to reach for on anything that must keep its sign.
_MINUS = str.maketrans({"−": "-", "–": "-", "—": "-"})


def _triple_of(row: Mapping[str, Any], table: Mapping[str, Any]):
    """One data row's (x, y, z) however the table lays it out, or None.

    Two layouts, and a caller should not care which: three axis columns, or one column
    holding the whole triple. Six of the corpus's coordinate tables are the second kind --
    `MNI coordinates (x, y, z)` over cells reading `- 52,- 42,56` -- and before
    `table_parse` reported `axis_cell` they had no axis columns at all, so every one of
    them fell to the whole-row number fallback that `match_rows` documents as
    over-attributing.
    """

    cells = row.get("cells") or []
    columns = table.get("axis_cols")
    if columns:
        try:
            return tuple(round(float(normalize_number(cells[column])), 1)
                         for column in columns)
        except (ValueError, IndexError):
            return None
    column = table.get("axis_cell")
    if column is None or column >= len(cells):
        return None
    found = TRIPLE_CELL.match(normalize_number(cells[column]))
    if not found:
        return None
    try:
        return tuple(round(float(value), 1) for value in found.groups())
    except ValueError:
        return None


def has_triple_source(table: Mapping[str, Any] | None) -> bool:
    """Whether a row's coordinates can be read from named columns rather than guessed."""

    return bool(table) and (
        bool(table.get("axis_cols")) or table.get("axis_cell") is not None
    )


def load_stage1(path: Path) -> dict[str, list[dict[str, Any]]]:
    """`{pubget table_id: [analysis]}` from `<study>/stage1/analyses.json`, in file order.

    The inner point list is normalized to `points`: a fresh parse writes `points` and the
    pond's own `analyses.jsonl` writes `coordinates`, and a caller should not have to know
    which file it was handed.
    """

    path = Path(path)
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    analyses = payload.get("analyses") if isinstance(payload, Mapping) else payload
    out: dict[str, list[dict[str, Any]]] = {}
    for analysis in analyses or []:
        if not isinstance(analysis, Mapping):
            continue
        entry = dict(analysis)
        entry["points"] = analysis.get("points") or analysis.get("coordinates") or []
        out.setdefault(str(analysis.get("table_id") or ""), []).append(entry)
    return out


# -- attributing rows to analyses ------------------------------------------


def _nums(cells: Iterable[str]) -> list[float]:
    """Every number in a row, for the fallback match.

    Through `normalize_number` rather than `_MINUS` alone: a publisher setting a space
    between a minus sign and its digits made `NUMTOK` find the magnitude and leave the sign,
    so the fallback matched a peak at -54 against one at +54 -- and, on `kzMj26hGWacQ`,
    matched nothing at all where the strict rule matched five rows, which is the wrong way
    round for a rule that is supposed to be looser.
    """

    values: list[float] = []
    for cell in cells:
        for token in NUMTOK.findall(normalize_number(cell)):
            try:
                values.append(float(token))
            except ValueError:
                pass
    return values


def _point_triples(points: Iterable[Mapping[str, Any]]) -> set[tuple[float, float, float]]:
    wanted: set[tuple[float, float, float]] = set()
    for point in points or []:
        coordinates = point.get("coordinates") or []
        if len(coordinates) != 3:
            continue
        try:
            wanted.add(tuple(round(float(value), 1) for value in coordinates))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
    return wanted


def match_rows(table: Mapping[str, Any] | None, points: Iterable[Mapping[str, Any]]) -> list[int]:
    """Body-row indices reporting one of `points`.

    Compares the coordinate columns only, whether that is three of them or one holding the
    triple. The whole-row fallback is reached solely when the header names neither, and it
    is the behaviour that over-attributes -- so a caller that cares can tell which path ran
    from `has_triple_source(table)`.
    """

    wanted = _point_triples(points)
    if not table or not wanted:
        return []

    strict = has_triple_source(table)
    hits: list[int] = []
    for index, row in enumerate(table["body"]):
        if row["type"] != "data":
            continue
        if strict:
            if _triple_of(row, table) in wanted:
                hits.append(index)
        else:
            have = {round(value, 1) for value in _nums(row["cells"])}
            if any(all(value in have for value in triple) for triple in wanted):
                hits.append(index)
    return hits


_DIGIT = re.compile(r"\d")


def _is_heading(row: Mapping[str, Any], table: Mapping[str, Any]) -> bool:
    """Whether a row heads the block beneath it rather than reporting a coordinate.

    `table_parse.read_table` already answers this for the two shapes it can see, and this
    adds a third: `Encoding | | | | | | r`, where the publisher put the block's statistic
    symbol in the last column, so the row has two filled cells with different text and
    `is_section` recognises neither shape.

    Recognised **here and not in `table_parse`**, deliberately. `markdown_table` renders a
    section row as a bolded first cell with the rest empty, and that markdown is inlined
    into `text.tables.txt`, whose sha256 *is* every record's `source_text_hash`. Promoting
    this row upstream would drop the "r", change the text, and invalidate every span offset
    in every record built against it. Attribution can afford to know things the rendering
    must not.

    Gated on the coordinate cells being empty and on no filled cell carrying a digit, which
    is what keeps `kzMj26hGWacQ`'s sub-region rows -- `Superior parietal gyrus | | B | 468.0`
    -- as the data rows they are.
    """

    if row.get("type") == "section":
        return True
    if row.get("type") != "data" or not has_triple_source(table):
        return False
    cells = row.get("cells") or []
    columns = table.get("axis_cols") or [table.get("axis_cell")]
    if any(column is not None and column < len(cells) and cells[column] for column in columns):
        return False
    filled = [cell for cell in cells if cell]
    return 1 <= len(filled) <= 2 and not any(_DIGIT.search(cell) for cell in filled)


def _section_blocks(
    body: Sequence[Mapping[str, Any]], table: Mapping[str, Any] | None = None
) -> list[list[int]]:
    """Data-row indices grouped by the heading above them."""

    blocks: list[list[int]] = [[]]
    for index, row in enumerate(body):
        if _is_heading(row, table) if table else row["type"] == "section":
            blocks.append([])
        else:
            blocks[-1].append(index)
    return [block for block in blocks if block]


def _row_triple(row: Mapping[str, Any], table: Mapping[str, Any]):
    """One data row's (x, y, z), or None if the coordinate cells are not numbers."""

    return _triple_of(row, table)


def sequential_partition(
    table: Mapping[str, Any] | None, analyses: Sequence[Mapping[str, Any]]
) -> dict[int, int] | None:
    """`{row: analysis index}` read off the parse's own ordering, or None.

    The parser walks a table top to bottom and hands each analysis a run of consecutive
    rows, so the split it produced *is* a partition of the data rows -- the information
    is already there and does not need rediscovering. Coordinate matching threw it away
    and asked instead "which analyses report this triple?", which on a paper that reports
    one peak under several contrasts answers "four of them" and marks the row contested.
    On the corpus that meant 22 of 77 rows on one table shown as unresolved when the
    parse had in fact assigned every one of them.

    Returned only when the reading is checkable and checks out: the header must name the
    coordinate columns -- three of them, or one holding the triple -- the point counts must
    account for every data row exactly, and each row's own x/y/z must equal the point the
    sequence predicts. Any disagreement means
    the rows and the parse are not in step and the caller falls back to matching. So this
    never *guesses* an ordering -- it confirms one, against the coordinates in the table.
    """

    if not table:
        return None
    if not has_triple_source(table):
        return None

    # Headings excluded, including the third shape only `_is_heading` sees: on
    # `YwwKWoEFwY3G` Table 1 the three phase headings carry a statistic symbol in the last
    # column, so counting them as data made 18 rows against 15 points and the reading was
    # declined on a mismatch that was not one.
    data_rows = [index for index, row in enumerate(table["body"])
                 if row["type"] == "data" and not _is_heading(row, table)]
    expected: list[tuple[int, tuple[float, float, float]]] = []
    for position, analysis in enumerate(analyses):
        for point in analysis.get("points") or []:
            coordinates = point.get("coordinates") or []
            if len(coordinates) != 3:
                return None
            try:
                expected.append(
                    (position, tuple(round(float(value), 1) for value in coordinates))
                )
            except (TypeError, ValueError):
                return None

    if len(expected) != len(data_rows) or not expected:
        return None

    owner: dict[int, int] = {}
    for row_index, (position, triple) in zip(data_rows, expected):
        if _row_triple(table["body"][row_index], table) != triple:
            return None
        owner[row_index] = position
    return owner


def attribute_rows(
    table: Mapping[str, Any] | None, analyses: Sequence[Mapping[str, Any]]
) -> tuple[dict[int, int], dict[int, list[int]]]:
    """`(owner, contested)` over the table's data rows.

    `owner[row] = analysis index` where exactly one analysis claims the row, or where a
    section block's unambiguous claims settle it. `contested[row] = [indices]` for the
    rest -- the same peak reported under several contrasts, which is a real finding and
    must stay visible rather than being assigned to whoever matched first.

    The parse's own row ordering is tried first and settles every row when it verifies;
    everything below is the fallback for a table it cannot be checked against.
    """

    if not table:
        return {}, {}

    ordered = sequential_partition(table, analyses)
    if ordered is not None:
        return ordered, {}

    claims: dict[int, list[int]] = {}
    for position, analysis in enumerate(analyses):
        for row in match_rows(table, analysis.get("points") or []):
            claims.setdefault(row, []).append(position)

    owner = {row: holders[0] for row, holders in claims.items() if len(holders) == 1}
    contested = {row: list(holders) for row, holders in claims.items() if len(holders) > 1}

    # A block whose unambiguous rows all belong to one analysis settles its contested
    # ones too: a table that names the contrast in a section heading has already said
    # which analysis the block is, and a repeated peak inside it is not evidence against
    # that.
    for block in _section_blocks(table["body"], table):
        anchors = {owner[row] for row in block if row in owner}
        if len(anchors) != 1:
            continue
        (holder,) = anchors
        for row in block:
            if row in contested and holder in contested[row]:
                owner[row] = holder
                del contested[row]

    return owner, contested


# -- linking a parsed analysis to an encoded one ---------------------------

WORD = re.compile(r"[a-z0-9+<>-]+")
STOP = {
    "the", "of", "and", "in", "for", "with", "a", "table", "results", "region", "regions",
    "cluster", "clusters", "brain", "significant", "analysis", "coordinates", "mni",
}
OPPOSED = (
    ({"left", "l"}, {"right", "r"}),
    ({"increased", "greater", "higher"}, {"decreased", "lower", "reduced"}),
)
DASHES = str.maketrans(
    {"−": "-", "–": "-", "—": "-", " ": " ", " ": " ", "→": ">"}
)


def _tokens(name: str | None) -> set[str]:
    """Normalize dashes first: otherwise 'CS-' and 'CS+' both collapse to 'cs' and a
    direction-reversed sibling scores the same as the correct one."""

    return {w for w in WORD.findall((name or "").translate(DASHES).lower()) if w not in STOP}


def _sides(name: str | None) -> tuple[set[str], set[str]] | None:
    """The token sets either side of the first '>' in a contrast-style name."""

    text = (name or "").translate(DASHES).lower()
    if ">" not in text:
        return None
    lhs, _, rhs = text.partition(">")
    return (
        {w for w in WORD.findall(lhs) if w not in STOP},
        {w for w in WORD.findall(rhs) if w not in STOP},
    )


def name_score(a: str | None, b: str | None) -> float:
    """Token overlap between a parsed analysis name and an encoded record's name.

    Two guards, both learned from real output: names differing only in laterality or in
    direction word would otherwise score high enough to match the wrong sibling, and a
    reversed contrast ("CS- > CS+" against "CS+ > CS-") would tie with the correct one.
    Attaching an encoding to the wrong sibling silently hides a missed-analysis case.
    """

    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    score = len(ta & tb) / min(len(ta), len(tb))
    for left, right in OPPOSED:
        if (ta & left and tb & right) or (ta & right and tb & left):
            score *= 0.5
    sa, sb = _sides(a), _sides(b)
    if sa and sb:
        # Upstream counted raw intersections here. That misses a reversal whenever the
        # two names share tokens on the same side: "Averted > Direct & Downward (T-test)"
        # against "Direct > Averted & Downward (T-test)" scores straight=2, crossed=2 on
        # raw counts, because "downward" and "t-test" sit on the right of both and drown
        # out the two tokens that actually moved. The pair then matched at 1.00 and the
        # two analyses swapped rows.
        #
        # Comparing each side by Jaccard instead makes the small distinguishing side
        # count for as much as the long shared one, which is what a reader does: the
        # left of a contrast name is short and is where the direction lives.
        straight = _jaccard(sa[0], sb[0]) + _jaccard(sa[1], sb[1])
        crossed = _jaccard(sa[0], sb[1]) + _jaccard(sa[1], sb[0])
        if crossed > straight:  # the contrast is reversed
            score *= 0.4
    return score


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left and not right:
        return 0.0
    return len(left & right) / len(left | right)


def name_overlap(a: str | None, b: str | None) -> float:
    """Symmetric token overlap, used only to break ties in `name_score`.

    `name_score` divides by the *smaller* token set, deliberately, so a short name can
    still match a longer one. The side effect is that a strict subset scores a perfect
    1.0: on `HU6mqxmtySg3`, "Proverbs > Literal sentences" scores 1.0 against all three of
    "Proverbs", "Transparent proverbs" and "Opaque proverbs > Literal sentences". Three
    ties at 1.0 broken by name ordering rotated the whole assignment by one, giving every
    analysis its neighbour's rows -- silently, and with a perfect score to vouch for it.

    Jaccard has no such blind spot, so it is what separates a subset from an identity
    once `name_score` has already decided both are plausible.
    """

    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


@dataclass
class Links:
    """Which parsed analysis each encoded one came from, and both sets of gaps."""

    #: record local_id -> (pubget table_id, sibling index, score)
    matched: dict[str, tuple[str, int, float]] = field(default_factory=dict)
    #: record local_ids no parsed sibling explains -- a name that drifted, or a parser miss
    unmatched_records: list[str] = field(default_factory=list)
    #: (table_id, sibling index) nobody encoded -- the `missed_analysis` signal
    unmatched_siblings: list[tuple[str, int]] = field(default_factory=list)


def link_analyses(
    record: Mapping[str, tuple[str, Sequence[str]]],
    parsed: Mapping[str, Sequence[Mapping[str, Any]]],
    table_map: Mapping[str, str] | None = None,
    threshold: float = 0.5,
    directions: Mapping[str, set[str]] | None = None,
) -> Links:
    """Join encoded analyses to the parsed ones they were read off.

    `record` is `{local_id: (name, [record Table local_ids])}`, `parsed` is
    `load_stage1`'s output, `table_map` is `{pubget table_id: record Table local_id}`.

    Two departures from the upstream per-record argmax. Candidates are restricted to the
    table the record already links to, which is information the standalone app did not
    have. And assignment is globally greedy rather than per record, because a per-record
    argmax can hand one parsed analysis to two encodings -- and "two encodings off one
    parse" is precisely the over-split finding, so it must not be papered over.

    `directions` is `{local_id: {cell directions}}`, and it exists for the parses stage 1
    split by statistic sign. Those siblings are named `<parent> (positive)` and
    `<parent> (negative)`, which no record analysis name resembles more than the other --
    a record naming its contrast by frequency band scores identically against both, and
    the tie then falls to whichever local_id sorts first. On `YwwKWoEFwY3G` that handed
    the two positive theta rows to `analysis-alpha-encoding-age`, and the reviewer, shown
    positive correlations, signed the alpha contrast positive. The sign is the one thing
    that does distinguish them, so it breaks the tie -- but only for a sibling carrying
    `split_direction`, so nothing else in the assignment moves.
    """

    pubget_of: dict[str, list[str]] = {}
    for pubget_id, local_id in (table_map or {}).items():
        pubget_of.setdefault(local_id, []).append(pubget_id)

    candidates: list[tuple[float, int, float, str, str, int]] = []
    for local_id, (name, tables) in record.items():
        allowed = [t for local in tables or [] for t in pubget_of.get(local, [])]
        signs = (directions or {}).get(local_id) or set()
        for table_id in allowed or list(parsed):
            for position, sibling in enumerate(parsed.get(table_id) or []):
                score = name_score(name, sibling.get("name"))
                if score < threshold:
                    continue
                split = sibling.get("split_direction")
                # 0 sorts first: agreement, or nothing to say. 1 is a sign-split sibling
                # whose direction this encoding's cells contradict.
                mismatch = int(bool(split) and bool(signs) and split not in signs)
                candidates.append((
                    score, mismatch, name_overlap(name, sibling.get("name")),
                    local_id, table_id, position,
                ))

    links = Links()
    taken_records: set[str] = set()
    taken_siblings: set[tuple[str, int]] = set()
    # Score first, then symmetric overlap to separate an identity from a subset, then the
    # ids so the result never depends on dict ordering. Dropping the overlap term rotates
    # the assignment on any paper whose analysis names nest -- see `name_overlap`.
    for score, _mismatch, _overlap, local_id, table_id, position in sorted(
        candidates, key=lambda c: (-c[0], c[1], -c[2], c[3], c[4], c[5])
    ):
        if local_id in taken_records or (table_id, position) in taken_siblings:
            continue
        links.matched[local_id] = (table_id, position, score)
        taken_records.add(local_id)
        taken_siblings.add((table_id, position))

    links.unmatched_records = sorted(set(record) - taken_records)
    links.unmatched_siblings = sorted(
        (table_id, position)
        for table_id, siblings in parsed.items()
        for position in range(len(siblings))
        if (table_id, position) not in taken_siblings
    )
    return links


# -- rendering -------------------------------------------------------------

_NUMERIC = re.compile(r"^[<>=~+−-]*\s*\d")


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


#: Gutter mark for a row this analysis reports, and for one it might.
_MINE = "✓"
_MAYBE = "?"


def _legend(entries: Sequence[tuple[str, str, str]]) -> str:
    """The key for the gutter column, printed against the table it explains.

    Stating the encoding in a sentence under a 77-row grid means reading the grid
    first and finding out what it meant afterwards. Only the marks a given table
    actually uses are listed, so a table with nothing contested does not raise the
    idea of contested rows at all.
    """

    if not entries:
        return ""
    chips = "".join(
        f'<span class="ns-key"><span class="ns-key-mark {cls}">{_esc(mark)}</span>{_esc(text)}</span>'
        for cls, mark, text in entries
    )
    return '<div class="ns-tbl-key">' + chips + "</div>"


def render_table_html(
    table: Mapping[str, Any] | None,
    *,
    owner: Mapping[int, int] | None = None,
    contested: Mapping[int, Sequence[int]] | None = None,
    highlight: Iterable[int] = (),
    tints: int = TINTS,
    note: str = "",
    missing: str = "",
) -> str:
    """The table as HTML, for a `<HyperText inline="true">`.

    Never returns an empty string. `extract_data_types` records the key as HyperText and
    Label Studio's task validation admits only `str` for it -- on import and on the PATCH
    the task sync issues -- so a table that cannot be read has to render as a visible
    warning rather than as nothing.

    Two colouring modes, and each uses **one** vocabulary rather than borrowing the
    other's. `owner=` numbers and tints every row by the analysis that claims it, for the
    table task, where a numbered sibling list sits directly below and the numbers are how
    the grid and that list are one artifact. `highlight=` marks one analysis's rows, for
    the contrast task, where there is no numbered list and only one analysis is in
    question -- so a row is this analysis's (✓), possibly this analysis's (?), or another
    analysis's (blank), and an ordinal would name siblings the reviewer has no key for.

    Mixing the two is what made the first version unreadable: a contrast task showed green
    checkmarks beside red rows reading "1,4", which asked the reviewer to hold a binary
    question and a seven-way identity in the same column.
    """

    if not table:
        return (
            '<div class="ns-warn">No coordinate table could be read'
            + (f" for {_esc(missing)}" if missing else "")
            + ". The split cannot be reviewed against the grid.</div>"
        )

    contested = contested or {}
    highlight = set(highlight)
    width = int(table["width"])
    out: list[str] = []

    caption = table.get("caption") or ""
    out.append(
        '<div class="ns-tbl-cap"><b>'
        + _esc(table.get("label") or "")
        + "</b>"
        + (" &mdash; " + _esc(caption) if caption else "")
        + "</div>"
    )

    # The counts belong in the legend, not in a note under the grid. The pane scrolls
    # at 42vh: this paper's Table 1 puts all three of a contrast's rows below the fold
    # behind 22 contested ones, so a reviewer who reads only what is on screen sees no
    # marked row at all and a note they have to scroll past the table to reach.
    total = sum(1 for row in table["body"] if row["type"] == "data")
    keys: list[tuple[str, str, str]] = []
    if owner is None:
        if highlight:
            keys.append(("ns-key-hit", _MINE, f"this analysis — {len(highlight)} of {total} rows"))
        if contested:
            keys.append(("ns-key-maybe", _MAYBE, f"may be this analysis — {len(contested)}"))
    else:
        if owner:
            keys.append(("ns-key-own", "1", f"the numbered analysis below — {len(owner)} rows"))
        if contested:
            keys.append(("ns-key-maybe", _MAYBE, f"claimed by more than one — {len(contested)}"))
    out.append(_legend(keys))

    out.append('<div class="ns-table"><table class="ns-tbl"><thead>')
    for row in table["header"]:
        cells = "".join(
            "<th" + (f' colspan="{int(cell["span"])}"' if int(cell["span"]) > 1 else "") + ">"
            + _esc(cell["text"])
            + "</th>"
            for cell in row
        )
        out.append("<tr><th></th>" + cells + "</tr>")
    out.append("</thead><tbody>")

    coord_cols = set(table.get("coord_cols") or [])
    for index, row in enumerate(table["body"]):
        if row["type"] == "section":
            out.append(
                f'<tr class="ns-sec"><td colspan="{width + 1}">' + _esc(row["text"]) + "</td></tr>"
            )
            continue

        classes: list[str] = []
        gutter = ""
        # Highlight first. A row that is both this analysis's and contested is a
        # settled question for the contrast reviewer -- it is one of theirs -- and
        # showing it as contested asked them to re-adjudicate the split from a task
        # that has no control for saying so.
        if index in highlight:
            classes.append("ns-hit")
            gutter = _MINE
        elif index in contested:
            classes.append("ns-maybe")
            # Ordinals only where a numbered sibling list gives them a referent.
            gutter = (
                ",".join(str(holder + 1) for holder in contested[index])
                if owner is not None
                else _MAYBE
            )
        elif owner is not None and index in owner:
            classes.append(f"ns-a{owner[index] % max(tints, 1)}")
            gutter = str(owner[index] + 1)

        cells = "".join(
            "<td"
            + _cell_class(position in coord_cols, value)
            + ">"
            + _esc(value)
            + "</td>"
            for position, value in enumerate(row["cells"])
        )
        opening = f'<tr class="{" ".join(classes)}">' if classes else "<tr>"
        out.append(opening + f'<td class="ns-gut">{_esc(gutter)}</td>' + cells + "</tr>")

    out.append("</tbody></table></div>")
    if note:
        out.append('<div class="ns-tbl-note">' + _esc(note) + "</div>")
    return "".join(out)


def is_numeric_cell(value: str | None) -> bool:
    """Does this cell hold a measurement rather than a name?

    Public because the exporter needs the same judgement when it picks a row's
    human-readable handle out of its non-coordinate cells, and two spellings of
    "looks like a number" would disagree on exactly the cells that matter -- `<0.001`,
    `−58`, `4/5`.
    """

    return bool(_NUMERIC.match((value or "").strip()))


def _cell_class(is_coord: bool, value: str) -> str:
    names = []
    if is_coord:
        names.append("ns-coord")
    if is_numeric_cell(value):
        names.append("ns-num")
    return f' class="{" ".join(names)}"' if names else ""


def attribution_note(
    table: Mapping[str, Any] | None,
    analyses: Sequence[Mapping[str, Any]],
    owner: Mapping[int, int],
    contested: Mapping[int, Sequence[int]],
) -> str:
    """What the colouring does not claim, for a reviewer about to judge the split.

    Only what the task does not already show. The analysis count is in the task's own
    label and the attributed and contested counts are in the legend above the grid, so
    stating them again cost three clauses and told nobody anything -- and buried the
    two facts here that are genuinely invisible: rows no analysis claimed, and a table
    with no x/y/z columns whose attribution is therefore a guess.

    What remains is still reported in full, including the counts that reflect badly on
    the attribution: a silent partial match reads as a complete one.
    """

    if not table:
        return ""
    data_rows = sum(1 for row in table["body"] if row["type"] == "data")
    sections = sum(1 for row in table["body"] if row["type"] == "section")
    parts: list[str] = []
    unclaimed = data_rows - len(owner) - len(contested)
    if unclaimed:
        parts.append(f"{unclaimed} row(s) are claimed by no analysis.")
    if not table.get("axis_cols"):
        parts.append(
            "This table names no x/y/z columns, so rows were matched on any number in "
            "the row and may be over-attributed."
        )
    parts.append(
        f"{sections} section heading(s) in the table."
        if sections
        else "No section headings, so the split rests on the caption and the text alone."
    )
    return " ".join(parts)
