# Linking Railway Accident Reports with Infrastructure Knowledge Graphs

This is the pipeline of my bachelor thesis at WU Vienna. It extracts infrastructure entities from railway accident investigation reports with an LLM, links them to entries of the ERA Register of Infrastructure (RINF) and integrates the result with the register into one knowledge graph.

## What you need

- Python 3.11+ and Poetry
- GraphDB on `http://localhost:7200` with a repository `rinf` (ruleset `empty`, context index on) that holds the RINF dump v9.0: `rinfplus.trig` from https://doi.org/10.5281/zenodo.21046969
- the ERAIL metadata from https://data.europa.eu/data/datasets/erail-investigations, sheet "Investigations" saved as UTF-8 CSV in `data/raw/erail/erail_2026-07-13.csv`

## How to run

The LLM output for all 380 reports of the corpus is archived in `data/interim/mentions`. Therefore, the numbers of the thesis can be recomputed without the reports and without an API key:

```
poetry install
poetry run python scripts/rinf_linking/prepare_rinf.py
poetry run python scripts/input_preparation/erail_map.py
poetry run python scripts/run_pipeline.py --from normalize
poetry run python scripts/evaluation/evaluate.py
```

The result tables are written to `results/evaluation`.

To start from the reports themselves, save them as `data/raw/reports/<doc_id>.pdf` and run `scripts/run_pipeline.py` without arguments. The manifest lists every report with its URL and checksum. A new extraction also needs a `GEMINI_API_KEY` in `.env`.

## What is where

- `scripts/`: the eight pipeline stages and the evaluation, with the prompt, queries, mapping and shapes next to the scripts that use them
- `data/raw/manifest.csv`: all reports of the corpus
- `data/interim/mentions/`: the extracted entities per report, and the archived LLM responses in `cache/`
- `results/evaluation/`: the result tables of the thesis, and the 150 links we verified by hand in `link_sample.csv`
