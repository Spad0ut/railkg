"""Normalizes entity names into matching keys: cleaned names and kilometre values"""

import argparse

from modules.config import INTERIM
from modules.manifest import read_manifest
from modules.names import normalize_entity_name
from modules.schemas import AccidentExtraction, NormalizedEntity, NormalizedExtraction


def normalize_document(extraction: AccidentExtraction) -> NormalizedExtraction:
    """Every entity with the matching key of its name, the rest of the record unchanged"""
    keys = (normalize_entity_name(entity.category, entity.name) for entity in extraction.entities)
    entities = [NormalizedEntity(**entity.model_dump(), normalized=key) for entity, key in zip(extraction.entities, keys)]
    return NormalizedExtraction(**extraction.model_dump(exclude={"entities"}), entities=entities)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    force = parser.parse_args().force

    output_dir = INTERIM / "normalized"
    output_dir.mkdir(parents=True, exist_ok=True)
    for row in read_manifest():
        if row["status"] != "downloaded":
            continue
        doc_id = row["doc_id"]
        output_path = output_dir / f"{doc_id}.json"
        if output_path.exists() and not force:
            print(f"exists, skipping: {output_path}")
            continue

        extraction = AccidentExtraction.model_validate_json((INTERIM / "mentions" / f"{doc_id}.json").read_text(encoding="utf-8"))
        normalized = normalize_document(extraction)
        output_path.write_text(normalized.model_dump_json(indent=2), encoding="utf-8")
        unnormalizable = sum(entity.normalized is None for entity in normalized.entities)
        print(f"{doc_id}: {len(normalized.entities)} entities, {unnormalizable} unnormalizable -> {output_path}")


if __name__ == "__main__":
    main()
