"""Structured backbone: maps ERAIL csv rows to Occurrence triples via RML"""

import argparse
import os

import morph_kgc
import pandas

from modules.config import INTERIM, PROCESSED, ROOT
from modules.countries import COUNTRY_TO_CODE
from modules.erail import read_erail_window

ACCIDENTS_PATH = PROCESSED / "accidents.ttl"


def select_backbone_rows() -> int:
    """Filter the raw export into erail_selected.csv, normalizing dates and countries"""
    frame = read_erail_window()
    selected = pandas.DataFrame({
        "ERAIL Occurrence": frame["ERAIL Occurrence"],
        "Date of occurrence": frame["Date of occurrence"],
        "Country code": frame["Country"].map(lambda name: COUNTRY_TO_CODE[name]),
        **frame[["Occurrence type", "Location name", "Location type", "Total fatalities", "Total serious injuries"]],
    })

    selected = selected.drop_duplicates(subset="ERAIL Occurrence")   # the export files CZ-6280 twice

    slice_path = INTERIM / "erail_selected.csv"
    slice_path.parent.mkdir(parents=True, exist_ok=True)
    selected.to_csv(slice_path, index=False, lineterminator="\n")
    return len(selected)


def materialize_backbone() -> int:
    """Runs morph-kgc over the RML mapping to produce accidents.ttl"""
    os.chdir(ROOT)  # morph-kgc resolves the mapping's relative csv path against cwd
    graph = morph_kgc.materialize(f"[Mapping]\nmappings={ROOT / 'scripts' / 'input_preparation' / 'mappings' / 'erail.rml.ttl'}")

    ACCIDENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    graph.serialize(destination=ACCIDENTS_PATH)
    return len(graph)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    force = parser.parse_args().force

    if ACCIDENTS_PATH.exists() and not force:
        print(f"exists, skipping: {ACCIDENTS_PATH}")
        return

    row_count = select_backbone_rows()
    triple_count = materialize_backbone()
    print(f"{row_count} rows -> {triple_count} triples -> {ACCIDENTS_PATH}")


if __name__ == "__main__":
    main()
