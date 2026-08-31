"""Resolve every gold slot to the thing it is about, so the scorer needs no schema.

The review layer addresses a *resolved* record -- `analyses[0].inference_settings` is a
reference into the study-level list, and an acquisition's `instrument` is reached
through `device`. Re-implementing that traversal in an experiment script produced 68
spurious "field not in record" misses out of 228 slots. `record.Record` is the module
that generated the review keys in the first place, so it is what resolves them here,
and the scorer downstream gets a flat job list with no schema dependency at all.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import record as record_module

ROOT = Path(__file__).resolve().parent


#: Slots the storage schema names differently from the extraction schema. Correction
#: paths are written against storage, so a path through one of these dead-ends unless
#: it is translated.
STORAGE_ALIASES = {"instrument": "device"}


def follow(rec: record_module.Record, node):
    """Resolve a reference to the entity it names, or pass the node through.

    A reference is stored as a bare local_id (sometimes wrapped in an ExtractedValue),
    and a path written against the storage shape continues *inside* the referenced
    entity. Without this, `analyses[0].inference_settings.inference_level` dead-ends on
    a string.
    """

    target = node
    if isinstance(node, dict) and set(node) <= {"value", "extraction_status", "evidence",
                                                "value_source"}:
        target = node.get("value")
    if isinstance(target, list) and len(target) == 1:
        target = target[0]
    if not isinstance(target, str):
        return node
    found = rec.entities.get((rec.class_of.get(target, ""), target))
    return found if found is not None else node


#: Classes with no `name` slot. Their local_id is an identifier, not a phrase: asking a
#: retriever to find "acquisition_fmri" in a paper is asking for a string no paper
#: contains, and it cost both locators about 20 points on the 22 slots it hit.
def describe(rec: record_module.Record, class_name: str, local_id: str) -> str:
    """A phrase that could plausibly appear in the paper, for entities with no name.

    Built from the entity's own extracted scalars -- an Acquisition is "fMRI", an
    InferenceSettings is "FWE 0.05" -- because those are the words the paper uses for
    it. Values only, never `slot=value`: the query is matched lexically and a slot name
    is a schema artifact that dilutes it.
    """

    named = rec.name_of(class_name, local_id)
    entity = rec.entity(class_name, local_id)
    if entity is None:
        return named
    if named and named != local_id:
        return named

    preferred, spare = [], []
    for slot, node in entity.items():
        if slot in ("local_id", "name", "title") or not isinstance(node, dict):
            continue
        if node.get("extraction_status") != "extracted" or "value" not in node:
            continue
        raw = node["value"]
        # A list renders as JSON through `display`, and `["CONN toolbox", "SPM12"]` is
        # not a phrase any paper contains. The items are.
        rendered = (" ".join(str(item) for item in raw) if isinstance(raw, list)
                    else record_module.display(raw))
        rendered = rendered.replace("_", " ").strip()
        if not rendered or len(rendered) > 60:
            continue
        (preferred if rec.priorities.get((class_name, slot)) == 0 else spare).append(rendered)

    facts = (preferred or spare)[:3]
    # Last resort: the identifier with its separators opened out. "preprocessing_fmri"
    # is not a phrase, but "fmri" is a word the paper does contain.
    return " ".join(facts) if facts else local_id.replace("_", " ")


def spans_of(node) -> list[tuple[int, int]]:
    sets = (node.get("evidence") or {}).get("sets") or [] if isinstance(node, dict) else []
    return [(s["start_char"], s["end_char"])
            for st in sets for s in st.get("spans") or []
            if isinstance(s.get("start_char"), int) and isinstance(s.get("end_char"), int)]


def value_of(node) -> str:
    if not isinstance(node, dict):
        return ""
    value = node.get("value")
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return "" if value in (None, "", []) else str(value)


def resolve(rec: record_module.Record, slot: dict) -> dict | None:
    """(field path, value, entity, the spans the LLM cited) for one gold slot."""

    path = slot["path"]

    if path.startswith("#"):
        # Review-derived: class, local_id and entity-relative path, matched as a
        # triple. The path alone is ambiguous across sibling entities.
        class_name, local_id, leaf_path = path[1:].split("|", 2)
        for field in rec.fields:
            if (field.class_name == class_name and field.local_id == local_id
                    and field.path == leaf_path):
                return {"field": f"{class_name.lower()}.{leaf_path}",
                        "value": value_of(field.node),
                        "entity": rec.name_of(field.class_name, field.local_id),
                        "llm_spans": spans_of(field.node)}
        return None

    if not path.startswith("@"):
        # Correction-derived: an absolute path into the record body. It is written
        # against the *storage* shape, so two things have to be bridged. A slot whose
        # value is a local_id is a reference and the path continues inside the entity
        # it names, not inside the string. And a few slots are renamed between the two
        # schemas -- storage says `instrument` where extraction says `device`.
        node = rec.body
        for step in re.findall(r"[^.\[\]]+", path):
            node = follow(rec, node)
            if isinstance(node, list):
                if not step.isdigit() or int(step) >= len(node):
                    return None
                node = node[int(step)]
            elif isinstance(node, dict):
                key = step if step in node else STORAGE_ALIASES.get(step)
                if key is None or key not in node:
                    return None
                node = node[key]
            else:
                return None
        owner = ""
        for field in rec.fields:
            if field.node is node:
                owner = rec.name_of(field.class_name, field.local_id)
                break
        return {"field": re.sub(r"\[\d+\]", "", path), "value": value_of(node),
                "entity": owner, "llm_spans": spans_of(node)}

    layer, scope, label = slot["layer"], slot.get("scope", ""), slot.get("label", "")

    if layer == "entities":
        # scope is the class, label is the instance.
        entity = rec.entity(scope, label)
        if entity is None:
            return None
        source, sets = rec.existence_evidence(scope, label)
        spans = [(s["start_char"], s["end_char"])
                 for st in sets for s in st.get("spans") or []
                 if isinstance(s.get("start_char"), int)]
        name = describe(rec, scope, label)
        return {"field": f"{scope.lower()}s.name", "value": name or label,
                "entity": name or label, "llm_spans": spans,
                "note": f"existence evidence from {source}" if source else ""}

    # `model` and `contrast`: scope is the instance, label names a row within it. A row
    # is matched on its leaf because the review UI prints the leaf, not the path.
    wanted = label.split(":")[-1].strip().replace(" ", "_").lower()
    best = None
    for field in rec.fields:
        if field.local_id != scope:
            continue
        if field.leaf.lower() == wanted or field.leaf.lower().startswith(wanted):
            best = field
            break
        if best is None and wanted in field.leaf.lower():
            best = field
    if best is None:
        return None
    return {"field": best.path, "value": value_of(best.node),
            "entity": rec.name_of(best.class_name, best.local_id),
            "llm_spans": spans_of(best.node)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--records", type=Path, default=ROOT / "data/records")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    gold = json.loads(args.gold.read_text(encoding="utf-8"))
    records: dict[str, record_module.Record | None] = {}
    jobs, unresolved = [], []

    for key, slot in sorted(gold.items()):
        if not (slot["positive"] or slot["negative"]):
            continue
        paper = slot["paper"]
        if paper not in records:
            file = args.records / f"{paper}.extraction.json"
            records[paper] = (record_module.Record(
                json.loads(file.read_text(encoding="utf-8"))) if file.is_file() else None)
        rec = records[paper]
        if rec is None:
            unresolved.append((key, "no record"))
            continue
        found = resolve(rec, slot)
        if found is None or not found["value"]:
            unresolved.append((key, "no field" if found is None else "no value"))
            continue
        jobs.append({"key": key, "paper": paper, **found,
                     "positive": [(s["start"], s["end"]) for s in slot["positive"]],
                     "negative": [(s["start"], s["end"]) for s in slot["negative"]]})

    args.out.write_text(json.dumps(jobs, indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    print(f"{len(jobs)} slots resolved, {len(unresolved)} not")
    reasons: dict[str, int] = {}
    for _key, why in unresolved:
        reasons[why] = reasons.get(why, 0) + 1
    print(f"  {reasons}")
    for key, why in unresolved[:8]:
        print(f"  UNRESOLVED {why}: {key}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
