"""Evaluation tables under results/evaluation: NIL statistics, the ERAIL agreement of site and section-endpoint entities, the integration matrix"""

import io
import json
import re
from collections import defaultdict

import pandas
from rapidfuzz import fuzz

from modules.config import INTERIM, PROCESSED, RESULTS, ROOT
from modules.graphdb import run_select
from modules.names import strip_kind_words
from modules.schemas import CATEGORIES

MATRIX_QUERY = ROOT / "scripts" / "evaluation" / "queries" / "integration_matrix.rq"
CEILING_CSV = ROOT / "scripts" / "evaluation" / "class_ceiling.csv"
NIL_REASONS = ["class-absent", "class-unlinked", "no-candidate", "unresolved"]
NAME_MATCH_SCORE = 90   # name-similarity floor for agreeing with the ERAIL location
OPERATIONAL_CLASSES = {"OperationalPoint", "SectionOfLine"}   # ERA classes whose entities count as one place of a document
OPERATIONAL_PLACE = "operational point or section"


def emit_nil_stats(records: list[dict]) -> None:
    """Per-document decision counts, NIL causes and link-margin medians"""
    frame = pandas.DataFrame([{
        "doc_id": record["doc_id"],
        "link": record["decision"] == "link",
        "site": record["entity"]["relation"] == "site" and record["decision"] == "link",
        **{reason: record["nil_reason"] == reason for reason in NIL_REASONS},
        "margin": record["margin"] if record["decision"] == "link" else None,
    } for record in records])

    stats = pandas.concat([frame, frame.assign(doc_id="TOTAL")]).groupby("doc_id").agg(
        records=("link", "size"), links=("link", "sum"), site_links=("site", "sum"),
        **{reason.replace("-", "_"): (reason, "sum") for reason in NIL_REASONS},
        link_margin_median=("margin", "median")).reset_index()
    stats["link_rate"] = (stats["links"] / stats["records"]).round(3)

    write_table(stats, "nil_stats")


def write_table(frame: pandas.DataFrame, name: str) -> None:
    """One evaluation table under results/evaluation"""
    output_path = RESULTS / "evaluation" / f"{name}.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False, lineterminator="\n")
    print(f"{len(frame)} rows -> {output_path}")


def emit_erail_agreement(records: list[dict]) -> None:
    """Per document and place, the agreeing site and section-endpoint names and the first register-linked one"""
    erail = pandas.read_csv(INTERIM / "erail_selected.csv", dtype=str, keep_default_na=False).set_index("ERAIL Occurrence")

    entities = defaultdict(lambda: defaultdict(bool))
    places = {}
    for record in sorted(records, key=lambda record: record["entity"]["relation"] != "site"):   # sites first
        entity = record["entity"]
        if entity["relation"] in ("site", "section_endpoint") and entity["category"] != "line":
            key = record["doc_id"], entity["name"]
            kind = OPERATIONAL_PLACE if entity["era_class"] in OPERATIONAL_CLASSES else entity["category"]
            entities[record["doc_id"]][entity["name"]] |= record["decision"] == "link"
            places[key] = kind if record["decision"] == "link" else places.get(key, kind)   # a link's kind wins

    rows = []
    for doc_id, names in sorted(entities.items()):
        location = erail.loc[doc_id, "Location name"]
        comparable = clean_erail_location(location)
        agreeing_names = [name for name in names if fuzz.token_set_ratio(clean_erail_location(name), comparable) >= NAME_MATCH_SCORE]
        by_place = defaultdict(list)
        for name in agreeing_names:
            by_place[places[doc_id, name]].append(name)

        document = {"doc_id": doc_id, "location_name": " ".join(location.split()),
                    "location_type": erail.loc[doc_id, "Location type"], "entities": "; ".join(names)}
        for place, members in by_place.items() or [("", [])]:
            linked_names = [name for name in members if names[name]]
            rows.append({**document, "place": place, "agreeing": "; ".join(members), "linked": linked_names[0] if linked_names else ""})

    frame = pandas.DataFrame(rows)
    agreeing = frame[frame["place"] != ""]
    linked = agreeing[agreeing["linked"] != ""]
    print(f"{agreeing['doc_id'].nunique()}/{frame['doc_id'].nunique()} documents agree with the ERAIL location "
          f"on {len(agreeing)} places, {linked['doc_id'].nunique()} documents and {len(linked)} places register-linked, "
          f"{(agreeing['doc_id'].value_counts() > 1).sum()} documents agree on more than one place")
    write_table(frame, "erail_agreement")


def clean_erail_location(raw: str) -> str:
    """The ERAIL location without the punctuation its column carries, then without kind words"""
    return strip_kind_words(re.sub(r"[,()№]", " ", raw))


def emit_integration_matrix(records: list[dict]) -> None:
    """Register ceiling, achieved levels and NIL causes per country per category"""
    achieved = pandas.read_csv(io.StringIO(run_select(MATRIX_QUERY.read_text(encoding="utf-8"))))
    ceiling = pandas.read_csv(CEILING_CSV).rename(columns={"class": "era_class"})
    register_entries = {(row.country, row.era_class.rsplit("/", 1)[-1]): row.registerEntries for row in ceiling.itertuples()}
    category_class = {**{label: category.era_class for label, category in CATEGORIES.items()}, "section of line": "SectionOfLine"}

    rows = []
    for row in achieved.itertuples():
        era_class = category_class[row.category]
        rows.append({"country": row.country, "category": row.category, "era_class": era_class,
                     "register_entries": register_entries.get((row.country, era_class), 0),   # no ceiling row = zero instances
                     "level1": 0, "integrated": row.integrated, "level3": row.level3, "level3_targets": row.level3Targets,
                     "awaiting_entry": row.awaitingEntry, "class_absent": row.classAbsent,
                     "class_unlinked": row.classUnlinked, "unresolved": row.unresolved})

    level1 = pandas.DataFrame([{"country": record["doc_id"].split("-")[0], "category": record["entity"]["category"]}
                               for record in records if record["entity"]["era_class"] is None]).groupby(["country", "category"]).size()
    for (country, label), count in level1.items():
        rows.append({"country": country, "category": label, "era_class": "", "register_entries": "",
                     "level1": count, "integrated": 0, "level3": 0, "level3_targets": 0,
                     "awaiting_entry": 0, "class_absent": 0, "class_unlinked": 0, "unresolved": 0})

    frame = pandas.DataFrame(rows).sort_values(["country", "category"])
    print(f"{int(frame['integrated'].sum())} integrated, {int(frame['level3'].sum())} level 3, "
          f"{int(frame['level1'].sum())} level 1 over {frame['country'].nunique()} countries")
    write_table(frame, "integration_matrix")


def main() -> None:
    records = [json.loads(line) for line in (PROCESSED / "links.jsonl").read_text(encoding="utf-8").splitlines()]

    emit_nil_stats(records)
    emit_erail_agreement(records)
    emit_integration_matrix(records)


if __name__ == "__main__":
    main()
