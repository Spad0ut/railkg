"""Extracts infrastructure entities from a document's evidence in one Gemini call, locating every printed surface"""

import argparse
import json
import re

from modules.config import INTERIM, ROOT
from modules.evidence import build_bundles
from modules.manifest import read_manifest
from modules.schemas import CATEGORIES, AccidentExtraction, EntityExtraction, LocatedEntity, Mention

from gemini import generate_structured

PROMPT_TEMPLATE = (ROOT / "scripts" / "mention_extraction" / "prompts" / "extraction_prompt.md").read_text(encoding="utf-8")
CATEGORY_LIST = "\n".join(f"- {label}: {category.definition}" for label, category in CATEGORIES.items())
EVIDENCE_WINDOW = 120   # characters either side of the span
DIACRITIC_LETTER_EDGE = re.compile(r"(?<=[À-ɏ])(?=.)|(?<=.)(?=[À-ɏ])")   # beside a Latin letter with a diacritic


def extract_document(doc_id: str, text_record: dict) -> AccidentExtraction:
    """The document's evidence through one call, halved on a truncated answer; every surface located and stamped"""
    bundles = build_bundles(text_record)
    evidence_text, unit_ranges = build_evidence_text(bundles)

    extracted = []
    work = [bundles]
    while work:
        bundle_slice = work.pop(0)
        slice_text, _ = build_evidence_text(bundle_slice)
        try:
            payload = generate_structured(render_prompt(slice_text), EntityExtraction)
        except json.JSONDecodeError:   # truncated answer: retry as halves
            if len(bundle_slice) == 1:
                raise
            middle = len(bundle_slice) // 2
            work = [bundle_slice[:middle], bundle_slice[middle:]] + work
            continue
        extracted += EntityExtraction.model_validate_json(payload["response_text"]).entities

    entities = []
    unlocated_entities = unlocated_surfaces = 0
    for entity in extracted:
        mentions = []
        for surface in dict.fromkeys([entity.name, *entity.surfaces]):
            matches = list(surface_pattern(surface).finditer(evidence_text))
            unlocated_surfaces += not matches
            mentions += [stamp_mention(surface, evidence_text, unit_ranges, match) for match in matches]
        if not mentions:
            unlocated_entities += 1
            continue
        mentions.sort(key=lambda mention: mention.char_start)
        entities.append(LocatedEntity(**entity.model_dump(), mentions=mentions))

    print(f"{doc_id}: {len(bundles)} sections, {len(evidence_text):,} of {len(text_record['text']):,} document chars "
          f"-> {len(entities)} entities, {sum(len(entity.mentions) for entity in entities)} mentions, "
          f"{unlocated_entities} entities without a located surface dropped, {unlocated_surfaces} surfaces not found")
    return AccidentExtraction(doc_id=doc_id, model_version=payload["model_version"], entities=entities)


def build_evidence_text(bundles: list[dict]) -> tuple[str, list[dict]]:
    """One text of all passages under their headings, with each unit's character range (a heading counts to its first unit)"""
    segments = []
    for bundle in bundles:
        segments.append((f"## {bundle['section']}\n", bundle["units"][0]))
        segments += [(unit["text"] + "\n", unit) for unit in bundle["units"]]
        segments.append(("\n", bundle["units"][-1]))

    unit_ranges, offset = [], 0
    for text, unit in segments:
        unit_ranges.append({"start": offset, "end": offset + len(text), "unit": unit})
        offset += len(text)
    return "".join(text for text, _ in segments), unit_ranges


def render_prompt(evidence_text: str) -> str:
    """The template with the category list and the evidence text substituted"""
    return PROMPT_TEMPLATE.replace("{category_list}", CATEGORY_LIST).replace("{evidence_text}", evidence_text)


def surface_pattern(surface: str) -> re.Pattern:
    """Whole-word, whitespace-tolerant pattern of a printed surface"""
    # some text layers set a letter with a diacritic apart from its word
    tokens = [DIACRITIC_LETTER_EDGE.sub(r"\\s*", re.escape(token)) for token in surface.split()]
    return re.compile(r"(?<!\w)" + r"\s+".join(tokens) + r"(?!\w)")


def stamp_mention(surface: str, evidence_text: str, unit_ranges: list[dict], match: re.Match) -> Mention:
    """The match with its offsets, the owning section's heading and first page, and the evidence snippet"""
    owner = next(unit_range["unit"] for unit_range in unit_ranges if unit_range["start"] <= match.start() < unit_range["end"])
    snippet = " ".join(evidence_text[max(0, match.start() - EVIDENCE_WINDOW):match.end() + EVIDENCE_WINDOW].split())
    return Mention(surface=surface, char_start=match.start(), char_end=match.end(),
                   heading=owner["section"], page=owner["page"], evidence=snippet)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    force = parser.parse_args().force

    output_dir = INTERIM / "mentions"
    output_dir.mkdir(parents=True, exist_ok=True)
    for row in read_manifest():
        if row["status"] != "downloaded":
            continue
        doc_id = row["doc_id"]
        output_path = output_dir / f"{doc_id}.json"
        if output_path.exists() and not force:
            print(f"exists, skipping: {output_path}")
            continue

        text_record = json.loads((INTERIM / "text" / f"{doc_id}.json").read_text(encoding="utf-8"))
        extraction = extract_document(doc_id, text_record)
        output_path.write_text(extraction.model_dump_json(indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
