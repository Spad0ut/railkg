"""Builds the gazetteer, the section table, the kilometric-post table and the class table from the RINF store"""

import argparse
import io
import re

import pandas

from modules.config import INTERIM, ROOT
from modules.graphdb import run_select
from modules.names import PSEUDO_NAME_BLOCKLIST, clean_name

QUERIES_DIR = ROOT / "scripts" / "rinf_linking" / "queries"

# check for line IDs inside a kilometric-post label
KM_LINE_PATTERNS = [re.compile(r"^(\d+)_"), re.compile(r"\((.+)\)$"), re.compile(r" on line (.+)$")]

# dominant country per named graph
GRAPH_COUNTRY = {
    "0010": "FI", "0024": "LT", "0025": "LV", "0026": "EE", "0051": "PL",
    "0052": "BG", "0053": "RO", "0054": "CZ", "0055": "HU", "0056": "SK",
    "0060": "IE", "0064": "IT", "0069": "FR", "0071": "ES", "0073": "EL",
    "0074": "SE", "0076": "NO", "0078": "HR", "0079": "SI", "0081": "AT",
    "0082": "LU", "0083": "IT", "0084": "NL", "0085": "CH", "0086": "DK",
    "0087": "FR", "0088": "BE", "0094": "PT", "1080": "DE", "1224": "LT",
    "3023": "AT", "3035": "AT", "3109": "FI", "3159": "FR", "3379": "IT",
    "3430": "FR", "3436": "FR", "3456": "IT", "3525": "IT", "3572": "IT",
    "3764": "AT", "3779": "SE", "3782": "AT", "3787": "AT", "3856": "IT",
    "3857": "IT", "3865": "AT", "3872": "SE", "3882": "AT", "3908": "IT",
    "3915": "CH", "60Z7": "FR", "CY76": "FR", "LQB6": "SE",
}


def load_rows(query_name: str) -> pandas.DataFrame:
    """Query rows with country, canonical URI coalesced to the version URI and cleaned name; pseudo-name rows dropped"""
    query = (QUERIES_DIR / f"{query_name}.rq").read_text(encoding="utf-8")
    rows = pandas.read_csv(io.StringIO(run_select(query)), dtype=str, keep_default_na=False)
    rows["country"] = [GRAPH_COUNTRY[graph.rsplit("/", 1)[1]] for graph in rows["graph"]]
    rows["canonical_uri"] = rows["canonical"].where(rows["canonical"] != "", rows["version_uri"])
    rows["name_clean"] = rows["name_raw"].map(clean_name)

    pseudo = rows["name_clean"].isin(PSEUDO_NAME_BLOCKLIST)
    print(f"{query_name}: {rows['version_uri'].nunique()} version resources, {int(pseudo.sum())} pseudo-name rows dropped")
    return rows[~pseudo]


def build_gazetteer(ops: pandas.DataFrame, tunnels: pandas.DataFrame,
                    crossings: pandas.DataFrame, sections: pandas.DataFrame) -> pandas.DataFrame:
    """Operational-point, tunnel and level-crossing name rows, one per name of a country and class: entry key, type code, line ids"""
    entries = (ops.assign(has_canonical=ops["canonical"] != "")
                  .sort_values(["has_canonical", "canonical_uri", "op_type"], ascending=[False, True, True])
                  .drop_duplicates(["country", "uopid"])[["country", "uopid", "canonical_uri", "op_type"]])
    variants = ops.drop_duplicates(["country", "uopid", "name_clean"])[["country", "uopid", "name_raw", "name_clean"]]
    endpoints = pandas.concat([sections[["country", "start_uopid", "line_id"]].rename(columns={"start_uopid": "uopid"}),
                               sections[["country", "end_uopid", "line_id"]].rename(columns={"end_uopid": "uopid"})])
    op_rows = variants.merge(entries, on=["country", "uopid"]).assign(era_class="OperationalPoint")
    op_rows = with_line_ids(op_rows, endpoints, ["country", "uopid"])

    tunnel_rows = with_line_ids(name_rows(tunnels, "Tunnel"), tunnels, ["country", "canonical_uri"])

    crossing_rows = name_rows(crossings, "LevelCrossing")
    crossing_rows["line_ids"] = [[] for _ in crossing_rows.index]   # the register attaches no line to a crossing

    columns = ["era_class", "uopid", "canonical_uri", "name_raw", "name_clean", "country", "op_type", "line_ids"]
    entry_name_rows = pandas.concat([op_rows[columns], tunnel_rows[columns], crossing_rows[columns]], ignore_index=True)
    return entry_name_rows.drop_duplicates(["country", "era_class", "name_raw"])


def with_line_ids(rows: pandas.DataFrame, source: pandas.DataFrame, entry_key: list[str]) -> pandas.DataFrame:
    """Adds the sorted distinct line ids touching each entry, empty when none"""
    by_entry = source[source["line_id"] != ""].groupby(entry_key)["line_id"].agg(lambda ids: sorted(set(ids))).to_dict()
    return rows.assign(line_ids=[by_entry.get(key, []) for key in rows[entry_key].itertuples(index=False, name=None)])


def name_rows(entries: pandas.DataFrame, era_class: str) -> pandas.DataFrame:
    """One row per distinct cleaned name of a register entry keyed by canonical URI alone"""
    return (entries.drop_duplicates(["country", "canonical_uri", "name_clean"])
                   [["country", "canonical_uri", "name_raw", "name_clean"]]
                   .assign(uopid="", op_type="", era_class=era_class))


def build_sections(sections: pandas.DataFrame) -> pandas.DataFrame:
    """One row per section entry with its endpoint uopids and line id"""
    entries = sections.sort_values(["country", "canonical_uri", "name_raw"]).drop_duplicates(["country", "canonical_uri"])
    return entries[["canonical_uri", "name_raw", "start_uopid", "end_uopid", "line_id", "country"]].reset_index(drop=True)


def build_kmposts(posts: pandas.DataFrame) -> pandas.DataFrame:
    """One row per kilometric-post entry that names a line, with its line id and kilometre value"""
    entries = posts.drop_duplicates(["country", "canonical_uri"]).copy()
    entries["line_id"] = entries["name_raw"].map(parse_km_line)
    entries["kilometer"] = entries["kilometer"].astype(float)

    unlined = entries[entries["line_id"].isna()]
    print(f"kilometric posts without a line, dropped: {unlined.groupby('country').size().to_dict()}")
    return entries.dropna(subset=["line_id"])[["country", "canonical_uri", "name_raw", "line_id", "kilometer"]].reset_index(drop=True)


def parse_km_line(label: str) -> str | None:
    """The line id inside a kilometric-post label, None when the label names no line"""
    for pattern in KM_LINE_PATTERNS:
        match = pattern.search(label)
        if match:
            return match.group(1)
    return None


def load_classes() -> pandas.DataFrame:
    """One row per country and ERA class with an entry in the register"""
    query = (QUERIES_DIR / "gazetteer_classes.rq").read_text(encoding="utf-8")
    rows = pandas.read_csv(io.StringIO(run_select(query)), dtype=str, keep_default_na=False)
    rows["country"] = rows["graph"].str.rsplit("/", n=1).str[1].map(GRAPH_COUNTRY)   # none for the reference graphs
    return rows.dropna(subset=["country"])[["country", "era_class"]].drop_duplicates()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    force = parser.parse_args().force

    output_dir = INTERIM / "rinf"
    output_paths = {name: output_dir / f"{name}.parquet" for name in ("gazetteer", "sections", "kmposts", "classes")}
    if all(path.exists() for path in output_paths.values()) and not force:
        print(f"exists, skipping: {output_dir}")
        return

    query_names = ("gazetteer_ops", "gazetteer_tunnels", "gazetteer_levelcrossings", "gazetteer_sections", "gazetteer_kmposts")
    ops, tunnels, crossings, sections, posts = (load_rows(name) for name in query_names)
    gazetteer = build_gazetteer(ops, tunnels, crossings, sections)
    section_table = build_sections(sections)
    kmposts = build_kmposts(posts)
    classes = load_classes()

    output_dir.mkdir(parents=True, exist_ok=True)
    gazetteer.to_parquet(output_paths["gazetteer"], index=False)
    section_table.to_parquet(output_paths["sections"], index=False)
    kmposts.to_parquet(output_paths["kmposts"], index=False)
    classes.to_parquet(output_paths["classes"], index=False)

    entries = gazetteer.drop_duplicates(["era_class", "country", "uopid", "canonical_uri"])
    for era_class, class_entries in entries.groupby("era_class"):
        print(f"{era_class}: {len(class_entries)} entries, {int(class_entries['line_ids'].map(len).gt(0).sum())} with line ids")
    print(f"KilometricPost: {len(kmposts)} entries over {len(kmposts.drop_duplicates(['country', 'line_id']))} lines, "
          + ", ".join(f"{country} {count}" for country, count in kmposts.groupby("country").size().items()))
    print(f"{len(gazetteer)} name rows, {len(section_table)} section entries -> {output_dir}")


if __name__ == "__main__":
    main()
