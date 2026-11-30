"""Rebuilds the KG from raw inputs: every stage in order, stopping at the first failure.

--force regenerates every stage output; --from <stage> (script name minus .py) runs
that stage and everything after it with force, skipping the stages before it
"""

import argparse
import pathlib
import subprocess
import sys

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent

STAGES = {
    "download_corpus": "input_preparation",
    "extract_text": "input_preparation",
    "prepare_rinf": "rinf_linking",
    "erail_map": "input_preparation",
    "llm_extract": "mention_extraction",
    "normalize": "mention_extraction",
    "link": "rinf_linking",
    "build_kg": "rinf_linking",
}
UNFORCED_STAGES = {"download_corpus", "build_kg"}   # resume from the manifest; always rebuild the store


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--force", action="store_true")
    group.add_argument("--from", dest="from_stage", choices=list(STAGES))
    arguments = parser.parse_args()

    stage_names = list(STAGES)
    selected = stage_names[stage_names.index(arguments.from_stage):] if arguments.from_stage else stage_names
    force = arguments.force or arguments.from_stage is not None
    for stage in selected:
        command = [sys.executable, str(SCRIPTS_DIR / STAGES[stage] / f"{stage}.py")]
        if force and stage not in UNFORCED_STAGES:
            command.append("--force")
        print(f"--- {stage}", flush=True)
        subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
