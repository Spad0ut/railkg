"""Loads config.yaml once at import"""

import pathlib

import yaml

# repository root
ROOT = pathlib.Path(__file__).resolve().parents[1]

CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))

# the data tree
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
PROCESSED = ROOT / "data" / "processed"
RESULTS = ROOT / "results"
