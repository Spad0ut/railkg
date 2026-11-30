"""Pipeline check: does one command produce a complete, linked KG?"""

import io
import json
import subprocess
import sys

import pandas

from modules.config import INTERIM, PROCESSED, ROOT
from modules.graphdb import run_count, run_select

RAILKG_PREFIXES = "PREFIX railkg: <https://w3id.org/railkg/> "


def main() -> None:
    checks = []

    rebuild = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_pipeline.py")])
    checks.append(("rebuild", rebuild.returncode == 0, f"run_pipeline exit {rebuild.returncode}"))

    occurrence_count = run_count(RAILKG_PREFIXES + "SELECT (COUNT(?occurrence) AS ?n) WHERE { ?occurrence a railkg:Occurrence }")
    backbone_rows = len(pandas.read_csv(INTERIM / "erail_selected.csv", dtype=str, keep_default_na=False))
    checks.append(("backbone", occurrence_count == backbone_rows,
                   f"{occurrence_count} Occurrences vs {backbone_rows} backbone rows"))

    records = [json.loads(line) for line in (PROCESSED / "links.jsonl").read_text(encoding="utf-8").splitlines()]
    links = [record for record in records if record["decision"] == "link"]
    incomplete_nodes = run_count(RAILKG_PREFIXES + """
        SELECT (COUNT(?link) AS ?n)
        WHERE { GRAPH <https://w3id.org/railkg/graph/accidents/entities> {
          ?link a railkg:InfrastructureLink
          FILTER(NOT EXISTS { ?link railkg:confidence ?confidence }) } }""")
    checks.append(("links", all(record["confidence"] is not None for record in links) and incomplete_nodes == 0,
                   f"{len(links)} links, {incomplete_nodes} nodes lacking confidence"))

    nil_count = sum(record["decision"] == "NIL" for record in records)
    checks.append(("nil rule", nil_count > 0, f"{nil_count} NIL records"))

    join_query = (ROOT / "scripts" / "rinf_linking" / "queries" / "cross_domain_join.rq").read_text(encoding="utf-8")
    join_rows = len(pandas.read_csv(io.StringIO(run_select(join_query))))
    checks.append(("cross-domain join", join_rows > 0, f"{join_rows} rows from cross_domain_join.rq"))

    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
    sys.exit(0 if all(ok for _, ok, _ in checks) else 1)


if __name__ == "__main__":
    main()
