"""Links normalized entities to RINF register entries (one decision per entity) and the two section endpoints to a section of line"""

import argparse
import json
import re
from collections import defaultdict

import pandas
import rapidfuzz

from modules.config import CONFIG, INTERIM, PROCESSED
from modules.manifest import read_manifest
from modules.names import clean_name
from modules.schemas import CATEGORIES, NormalizedEntity, NormalizedExtraction

CHAIN_LIMIT = 5     # sections per chain
GAZETTEER_CLASSES = {"OperationalPoint", "Tunnel", "LevelCrossing"}
LINKED_CLASSES = GAZETTEER_CLASSES | {"KilometricPost"}
KM_TOLERANCE = 0.5      # nearest-post acceptance radius, km
LABEL_KM_PATTERN = re.compile(r"^EK\d* (\d+),(\d{3})")          # EK 011,771-36
NAME_KM_PATTERN = re.compile(r"km\s*(\d+)[\s,](\d{3})(?!\d)")   # km 11,771 or km 11 771 after name cleaning
NUMERIC_RUN = re.compile(r"\d+")
RANK_KEYS = ("similarity", "ratio", "line_ref")   # a candidate's ranking order
SPACE_IN_NUMBER = re.compile(r"(?<=\d)\s+(?=\d)")   # 81 000
TARGET_CLASSES = {label: category.era_class if category.era_class in LINKED_CLASSES else None for label, category in CATEGORIES.items()}


def link_document(doc_id: str, extraction: NormalizedExtraction, gazetteer: pandas.DataFrame,
                  sections: pandas.DataFrame, kmposts: pandas.DataFrame, classes: pandas.DataFrame) -> list[dict]:
    """All entity records of one document, then its section and kilometric-post records"""
    entities = [linking_entity(entity) for entity in extraction.entities]
    line_keys = {line_number(entity["name"]) for entity in entities if entity["category"] == "line"} - {""}
    partitions = {era_class: gazetteer[gazetteer["era_class"] == era_class].reset_index(drop=True) for era_class in GAZETTEER_CLASSES}
    country_classes = set(classes["era_class"])

    records = []
    for entity in entities:
        if entity["target_class"] == "KilometricPost":
            continue
        km_crossing = match_km_crossings(entity, partitions["LevelCrossing"]) if entity["target_class"] == "LevelCrossing" else None
        if km_crossing:
            candidates, decision = km_crossing
        else:
            candidates = score_candidates(entity, partitions[entity["target_class"]], line_keys) if entity["target_class"] else []
            decision = decide_link(candidates, missing_candidate_reason(entity, country_classes))
        records.append(entity_record(doc_id, entity, candidates, decision))

    records += resolve_section(doc_id, records, sections)
    km_entities = [entity for entity in entities if entity["target_class"] == "KilometricPost"]
    records += resolve_km_posts(doc_id, km_entities, records, line_keys, kmposts, gazetteer, sections, country_classes)

    links = [record for record in records if record["decision"] == "link"]
    targeted = sum(1 for entity in entities if entity["target_class"])
    sites = sum(record["entity"]["relation"] == "site" for record in links)
    print(f"{doc_id}: {len(entities)} entities ({targeted} with a register target) -> {len(links)} links ({sites} site)")
    return records


def linking_entity(entity: NormalizedEntity) -> dict:
    """The entity as the linking record carries it: target class, ERA projection, relation and mentions"""
    era_class, era_op_type, _ = CATEGORIES[entity.category]
    return {"target_class": TARGET_CLASSES[entity.category], "normalized": entity.normalized, "category": entity.category,
            "name": entity.name, "era_class": era_class, "era_op_type": era_op_type, "endpoint_keys": [], "relation": entity.relation,
            "relation_detail": entity.relation_detail, "confidence": entity.confidence,
            "mentions": [mention.model_dump() for mention in entity.mentions]}


def line_number(text: str) -> str:
    """A printed line name or a register line id reduced to its first digit run, without leading zeros and spaces inside"""
    match = NUMERIC_RUN.search(SPACE_IN_NUMBER.sub("", text))
    return match.group().lstrip("0") if match else ""


def match_km_crossings(entity: dict, partition: pandas.DataFrame) -> tuple[list[dict], dict] | None:
    """Kilometre-labelled crossing entries matched on the exact km the name quotes; None when either side carries none"""
    quoted = NAME_KM_PATTERN.search(entity["normalized"])
    label_kms = partition["name_raw"].str.extract(LABEL_KM_PATTERN)
    coded = label_kms[0].notna()
    if not quoted or not coded.any():
        return None

    km = float(f"{quoted.group(1)}.{quoted.group(2)}")
    kms = (label_kms[coded][0] + "." + label_kms[coded][1]).astype(float)
    hits = partition.loc[kms[kms == km].index]
    candidates = [{"canonical_uri": row.canonical_uri, "name": row.name_raw, "kilometer": km} for row in hits.itertuples()]

    if not candidates:
        decision = nil_decision("no-candidate")
    elif len(candidates) > 1:
        decision = nil_decision("unresolved")
    else:
        decision = link_decision({"uopid": "", "canonical_uri": candidates[0]["canonical_uri"]}, 1.0)
    return candidates, decision


def nil_decision(nil_reason: str, margin: float | None = None) -> dict:
    """A NIL decision with its reason"""
    return {"decision": "NIL", "nil_reason": nil_reason, "chosen": None, "confidence": None, "margin": margin}


def link_decision(chosen: dict, confidence: float, margin: float | None = None) -> dict:
    """A link decision on the chosen register entry"""
    return {"decision": "link", "nil_reason": None, "chosen": chosen, "confidence": confidence, "margin": margin}


def score_candidates(entity: dict, partition: pandas.DataFrame, line_keys: set) -> list[dict]:
    """Rows of the class table at tau_candidate, one candidate per register entry, ranked by similarity, plain ratio and line evidence"""
    matches = rapidfuzz.process.extract(entity["normalized"], partition["name_clean"], scorer=rapidfuzz.fuzz.token_set_ratio,
                                        score_cutoff=CONFIG["linking"]["tau_candidate"], limit=None)

    candidates = []
    for _, similarity, index in matches:
        row = partition.loc[index]
        candidates.append({"uopid": row["uopid"], "canonical_uri": row["canonical_uri"], "name": row["name_raw"], "op_type": row["op_type"],
                           "similarity": round(similarity, 1), "ratio": round(rapidfuzz.fuzz.ratio(entity["normalized"], row["name_clean"]), 1),
                           "line_ref": 100 * bool(line_keys & {line_number(line_id) for line_id in row["line_ids"]})})

    best_per_entry = {}
    for candidate in candidates:
        incumbent = best_per_entry.get(candidate["canonical_uri"])
        if incumbent is None or rank_candidate(candidate) > rank_candidate(incumbent):
            best_per_entry[candidate["canonical_uri"]] = candidate
    return sorted(best_per_entry.values(), key=rank_candidate, reverse=True)


def rank_candidate(candidate: dict) -> tuple:
    """The candidate's values in ranking order"""
    return tuple(candidate[key] for key in RANK_KEYS)


def missing_candidate_reason(entity: dict, country_classes: set) -> str:
    """The NIL reason of an entity without candidates"""
    if not entity["era_class"]:
        return "no-candidate"
    if entity["era_class"] not in country_classes:
        return "class-absent"
    return "no-candidate" if entity["target_class"] else "class-unlinked"


def decide_link(candidates: list[dict], missing_reason: str) -> dict:
    """Top candidate at the floor of its line evidence, leading the next candidate by tau_margin, else NIL"""
    linking = CONFIG["linking"]
    if not candidates:
        return nil_decision(missing_reason)

    top = candidates[0]
    rival = candidates[1] if len(candidates) > 1 else dict.fromkeys(RANK_KEYS, 0.0)
    margin = round(next((top[key] - rival[key] for key in RANK_KEYS if top[key] != rival[key]), 0.0), 1)
    floor = linking["tau_link_on_line"] if top["line_ref"] else linking["tau_link"]

    if top["similarity"] < floor or margin < linking["tau_margin"]:
        return nil_decision("unresolved", margin)
    chosen = {"uopid": top["uopid"], "canonical_uri": top["canonical_uri"]}
    return link_decision(chosen, top["similarity"] / 100, margin)


def entity_record(doc_id: str, entity: dict, candidates: list[dict], decision: dict) -> dict:
    """One links.jsonl record: the entity with its occurrences, the best candidates and the decision"""
    return {"doc_id": doc_id, "entity": entity, "candidates": candidates[:CONFIG["linking"]["top_k"]], **decision}


def resolve_section(doc_id: str, records: list[dict], sections: pandas.DataFrame) -> list[dict]:
    """One record per section of the one shortest chain joining the two endpoints, else one NIL record"""
    endpoints = [record for record in records if record["entity"]["relation"] == "section_endpoint"
                 and record["entity"]["target_class"] == "OperationalPoint"]
    if not endpoints:
        return []
    if len(endpoints) != 2:
        print(f"{doc_id}: {len(endpoints)} section endpoints, no section resolved")
        return []

    section_rows = sections.to_dict("records")
    adjacency = defaultdict(list)
    for section in section_rows:
        adjacency[section["start_uopid"]].append((section["end_uopid"], section))
        adjacency[section["end_uopid"]].append((section["start_uopid"], section))
    # a site of a gazetteer class the register holds, linked or not
    sites = [record for record in records if record["entity"]["relation"] == "site"]
    site_class_present = any(record["entity"]["target_class"] and record["nil_reason"] != "class-absent" for record in sites)
    relation = "route_point" if site_class_present else "site"

    uopids = [endpoint["chosen"]["uopid"] if endpoint["decision"] == "link" else None for endpoint in endpoints]
    chains = find_chains(adjacency, uopids) if all(uopids) else []
    chain_sections = {section["canonical_uri"]: section for chain in chains for section in chain}
    touching = [section for section in section_rows if section["start_uopid"] in uopids or section["end_uopid"] in uopids]
    candidate_rows = list(chain_sections.values()) or touching
    candidates = [{"canonical_uri": section["canonical_uri"], "name": section["name_raw"], "start_uopid": section["start_uopid"],
                   "end_uopid": section["end_uopid"], "line_id": section["line_id"]} for section in candidate_rows]

    names = [endpoint["entity"]["name"] for endpoint in endpoints]
    # endpoint keys of the endpoints the KG holds as entities
    endpoint_keys = [endpoint["entity"]["normalized"] for endpoint in endpoints if endpoint["entity"]["era_class"]]
    entity = {"target_class": "SectionOfLine", "normalized": " - ".join(sorted(clean_name(name) for name in names)),
              "category": "section of line", "name": " - ".join(names), "era_class": "SectionOfLine", "era_op_type": None,
              "endpoint_keys": endpoint_keys, "relation": relation, "relation_detail": None,
              "confidence": min(endpoint["entity"]["confidence"] for endpoint in endpoints),
              "mentions": endpoints[0]["entity"]["mentions"][:1]}

    if len(chains) != 1:
        return [entity_record(doc_id, entity, candidates, nil_decision("no-candidate" if all(uopids) and not chains else "unresolved"))]
    confidence = min(endpoint["confidence"] for endpoint in endpoints)
    decisions = [link_decision({"uopid": "", "canonical_uri": section["canonical_uri"]}, confidence) for section in chains[0]]
    return [entity_record(doc_id, entity, candidates, decision) for decision in decisions]


def find_chains(adjacency: dict, uopids: list[str]) -> list:
    """The shortest section chains joining two operational points within the section limit, same-line chains preferred"""
    chains, frontier, depth, length = [], [(uopids[0], [])], {uopids[0]: 0}, 0
    while frontier and not chains and length < CHAIN_LIMIT:
        length += 1
        next_frontier = []
        for point, chain in frontier:
            for neighbour, section in adjacency[point]:
                if neighbour == uopids[1]:
                    chains.append(chain + [section])
                elif depth.setdefault(neighbour, length) == length:
                    next_frontier.append((neighbour, chain + [section]))
        frontier = next_frontier

    same_line = [chain for chain in chains if len({section["line_id"] for section in chain}) == 1]
    return same_line or chains


def resolve_km_posts(doc_id: str, km_entities: list[dict], records: list[dict], line_keys: set, kmposts: pandas.DataFrame,
                     gazetteer: pandas.DataFrame, sections: pandas.DataFrame, country_classes: set) -> list[dict]:
    """One record per kilometric-post entity: the nearest post on a line the document names, else on a line of its linked site entities"""
    site_lines = set()
    for record in records:
        if record["decision"] != "link" or record["entity"]["relation"] != "site":
            continue
        if record["entity"]["target_class"] == "OperationalPoint":
            op_rows = gazetteer[(gazetteer["era_class"] == "OperationalPoint") & (gazetteer["uopid"] == record["chosen"]["uopid"])]
            site_lines |= {line for line_ids in op_rows["line_ids"] for line in line_ids}
        elif record["entity"]["target_class"] == "SectionOfLine":
            site_lines |= set(sections.loc[sections["canonical_uri"] == record["chosen"]["canonical_uri"], "line_id"])

    ref_matched = kmposts["line_id"].map(lambda line_id: line_number(line_id) in line_keys)
    pool = kmposts[ref_matched] if ref_matched.any() else kmposts[kmposts["line_id"].isin(site_lines)]
    pool_line_count = pool["line_id"].nunique()

    km_records = []
    for entity in km_entities:
        ranked = pool.assign(delta=(pool["kilometer"] - entity["normalized"]).abs().round(3)).sort_values(["delta", "canonical_uri"])
        candidates = [{"canonical_uri": row.canonical_uri, "name": row.name_raw, "line_id": row.line_id,
                       "kilometer": row.kilometer, "delta_km": row.delta}
                      for row in ranked.itertuples()]

        if "KilometricPost" not in country_classes:
            decision = nil_decision("class-absent")
        elif not candidates or candidates[0]["delta_km"] > KM_TOLERANCE:
            decision = nil_decision("no-candidate")
        elif len(candidates) > 1 and candidates[1]["delta_km"] == candidates[0]["delta_km"]:
            decision = nil_decision("unresolved")
        else:
            chosen = {"uopid": "", "canonical_uri": candidates[0]["canonical_uri"]}
            decision = {**link_decision(chosen, round(1 / pool_line_count, 3)), "delta_km": candidates[0]["delta_km"]}
        km_records.append(entity_record(doc_id, entity, candidates, decision))
    return km_records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    force = parser.parse_args().force

    linkable_rows = [row for row in read_manifest() if row["status"] == "downloaded"]
    extractions = {}
    for row in linkable_rows:
        record_text = (INTERIM / "normalized" / f"{row['doc_id']}.json").read_text(encoding="utf-8")
        extractions[row["doc_id"]] = NormalizedExtraction.model_validate_json(record_text)
    output_path = PROCESSED / "links.jsonl"
    if output_path.exists() and not force:
        linked_ids = {json.loads(line)["doc_id"] for line in output_path.read_text(encoding="utf-8").splitlines()}
        if linked_ids == {doc_id for doc_id, extraction in extractions.items() if extraction.entities}:
            print(f"exists, skipping: {output_path}")
            return
        print("corpus changed, relinking")

    gazetteer = pandas.read_parquet(INTERIM / "rinf" / "gazetteer.parquet")
    sections = pandas.read_parquet(INTERIM / "rinf" / "sections.parquet")
    kmposts = pandas.read_parquet(INTERIM / "rinf" / "kmposts.parquet")
    classes = pandas.read_parquet(INTERIM / "rinf" / "classes.parquet")

    records = []
    for row in linkable_rows:
        doc_id = row["doc_id"]
        country_gazetteer = gazetteer[gazetteer["country"] == row["country"]]
        country_sections = sections[sections["country"] == row["country"]]
        country_kmposts = kmposts[kmposts["country"] == row["country"]]
        country_classes = classes[classes["country"] == row["country"]]
        records += link_document(doc_id, extractions[doc_id], country_gazetteer, country_sections, country_kmposts, country_classes)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as output_file:
        for record in records:
            output_file.write(json.dumps(record, ensure_ascii=False) + "\n")
    links = [record for record in records if record["decision"] == "link"]
    sites = sum(record["entity"]["relation"] == "site" for record in links)
    print(f"{len(records)} records -> {len(links)} links ({sites} site) -> {output_path}")


if __name__ == "__main__":
    main()
