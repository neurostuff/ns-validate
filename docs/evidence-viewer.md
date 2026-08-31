# The standalone evidence viewer

```bash
python3 viewer.py xevP8UDRAVh9        # -> viewer/xevP8UDRAVh9.html
```

One record, one HTML file, no server and no network: the extraction as a graph, the
paper beside it, and every field wired to the sentences it was read from. It is for
showing a record to someone who is not going to log into Label Studio — a
collaborator, a reviewer deciding whether the extraction is worth trusting, a
reader of a paper about the extraction. The review layer asks a reviewer for a
verdict; this asks nothing and only shows the warrant.

## Why two views rather than one

The link between a field and its text is directional, and the two directions answer
different questions.

- **Graph → text.** *Where does this value come from?* You start from a value you
  doubt, and you want the sentence. So the graph's inspector lists every field of the
  selected element, and clicking one paints its spans, scrolls to the first, and
  quotes them under the row.
- **Text → graph.** *What was taken from this sentence?* You start from a passage —
  often one you think was misread — and you want every field that leans on it. So any
  highlight is clickable in either view and names the fields citing it, and the text
  view's checklist paints whole elements at once.

The text pane is fixed and only what sits beside it swaps, so switching direction never
costs the reader their place in the paper — and a selection carries across: a node
opened in the graph is already ticked when the text view opens.

## Colour, and why colour is not enough

Hue names the family (analyses, sample, acquisition…), taken in the fixed slot order
of the data-viz reference palette. Lightness, chroma and a small hue offset separate
the instances *inside* a family, so "which kind of thing" and "which one of them" are
both legible without a legend lookup.

Six analyses cannot be six distinguishable steps of one blue. Measured in OKLab ×100
with deuteranopia, protanopia and tritanopia simulated, adjacent instance steps in the
largest families fall to ΔE 1–3 — far under the ΔE 8 the palette's own gate wants.
That is inherent to the requirement (one colour per instance, hue reserved for the
family), not a palette that can be re-stepped out of it.

So instance identity is carried three times over, and colour is the weakest of them:

1. an **underline pattern** per instance — solid, dashed, dotted, long-dash — drawn in
   the instance's colour and repeated on its swatch in the checklist, so the mapping is
   learnable from the list;
2. a **hover title** on every highlight naming the elements it belongs to;
3. a **click** on any highlight listing the exact fields, with their values.

A sentence supporting several elements gets a second bar; past two, that bar becomes
one colour segment per element rather than a stack of bars — three or more stacked bars
run into the next line of text.

## Offsets are the contract

Every span is `[start_char, end_char)` into the record's own source text, the file
whose sha256 is `extraction_metadata.source_text_hash`
(`data/texts/<id>/processed/local/text.tables.txt` for a locally built record). The
viewer therefore renders the text **verbatim** — it never strips a markdown `##`, never
rewrites whitespace, never re-flows a table — because a single edited character
silently shifts every later highlight. Headings are styled by hiding the marker
characters in place; the characters are still there and still counted.

If a span ever fails to line up, suspect the text file before the viewer: the record and
the text are only a pair when the hash matches.

## Layout is deterministic

The force layout runs a fixed number of ticks from fixed starting positions, with every
force capped per tick, so the same record always produces the same picture — a file
mailed to two people is the same file. Family anchor points keep related elements
together; without them the analyses (which reference nearly everything) pull the whole
graph into one ball.
