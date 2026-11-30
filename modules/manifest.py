"""The corpus manifest (data/raw/manifest.csv)"""

import pandas

from modules.config import RAW

MANIFEST_PATH = RAW / "manifest.csv"


def read_manifest() -> list[dict]:
    return pandas.read_csv(MANIFEST_PATH, dtype=str, keep_default_na=False).to_dict("records")


def append_row(row: dict) -> None:
    pandas.DataFrame([row]).to_csv(MANIFEST_PATH, mode="a", header=False, index=False, lineterminator="\n")


def update_status(doc_id: str, status: str) -> None:
    frame = pandas.read_csv(MANIFEST_PATH, dtype=str, keep_default_na=False)
    frame.loc[frame["doc_id"] == doc_id, "status"] = status
    frame.to_csv(MANIFEST_PATH, index=False, lineterminator="\n")
