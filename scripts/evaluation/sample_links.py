"""The hand-check sheet under results/evaluation: a seeded random sample of register-linked places agreeing with the ERAIL location"""

import json
import random

import pandas

from modules.config import INTERIM, PROCESSED, RESULTS

SAMPLE = 150
SEED = 1000
SHEET = RESULTS / "evaluation" / "link_sample.csv"

agreement = pandas.read_csv(RESULTS / "evaluation" / "erail_agreement.csv", dtype=str, keep_default_na=False)
places = agreement[agreement["linked"] != ""]

links = {}
for line in open(PROCESSED / "links.jsonl", encoding="utf-8"):
    record = json.loads(line)
    if record["chosen"] and record["entity"]["relation"] in ("site", "section_endpoint") and record["entity"]["category"] != "line":
        links.setdefault((record["doc_id"], record["entity"]["name"]), []).append(record)

register = pandas.concat([pandas.read_parquet(INTERIM / "rinf" / table) for table in ("gazetteer.parquet", "kmposts.parquet", "sections.parquet")])
register["type"] = register["op_type"].fillna(register["line_id"])
register = register.groupby("canonical_uri").agg(name=("name_raw", lambda names: " / ".join(sorted(set(names)))), type=("type", "first"), country=("country", "first"))

rows = []
for _, row in places.iterrows():
    records = links[(row["doc_id"], row["linked"])]
    entries = register.loc[[record["chosen"]["canonical_uri"] for record in records]]
    rows.append({"doc_id": row["doc_id"], "erail_location": row["location_name"], "extracted_name": row["linked"],
                 "category": records[0]["entity"]["category"], "relation": records[0]["entity"]["relation"],
                 "evidence": records[0]["entity"]["mentions"][0]["evidence"][:300],
                 "register_name": "; ".join(entries["name"]), "register_type": entries["type"].iloc[0], "register_country": entries["country"].iloc[0],
                 "uopid": "; ".join(filter(None, (record["chosen"]["uopid"] for record in records))), "register_uri": "; ".join(entries.index)})

random.seed(SEED)
sheet = pandas.DataFrame(random.sample(rows, SAMPLE)).sort_values("doc_id")
verdicts = pandas.read_csv(SHEET, dtype=str, keep_default_na=False)[["doc_id", "extracted_name", "verdict"]] if SHEET.exists() else pandas.DataFrame(columns=["doc_id", "extracted_name", "verdict"])
sheet.merge(verdicts, how="left").fillna({"verdict": ""}).to_csv(SHEET, index=False, encoding="utf-8-sig")
