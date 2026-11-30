"""Gemini client: cache-first structured generation"""

import datetime
import functools
import hashlib
import json
import os

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel

from modules.config import CONFIG, INTERIM, ROOT

CACHE_DIRECTORY = INTERIM / "mentions" / "cache"
TEMPERATURE = 0
RETRY_OPTIONS = {"initial_delay": 60}   # 60 s waits on 408/429/5xx, flat under the SDK's 60 s cap; the SDK default quits after ~15 s


def generate_structured(prompt_text: str, response_schema: type[BaseModel]) -> dict:
    """One schema-constrained generation, cache-first; returns the cache entry, raising on a truncated answer"""
    llm = CONFIG["llm"]
    schema_text = json.dumps(response_schema.model_json_schema(), sort_keys=True)
    key_material = llm["model"] + (llm["thinking_level"] or "") + prompt_text + schema_text   # null must not change pre-existing keys
    cache_key = hashlib.sha256(key_material.encode("utf-8")).hexdigest()
    cache_path = CACHE_DIRECTORY / f"{cache_key}.json"

    if not cache_path.exists():
        generation_config = {
            "temperature": TEMPERATURE,
            "response_mime_type": "application/json",
            "response_schema": response_schema,
        }
        if llm["thinking_level"]:
            generation_config["thinking_config"] = {"thinking_level": llm["thinking_level"]}
        response = gemini_client().models.generate_content(model=llm["model"], contents=prompt_text, config=generation_config)

        cache_entry = {
            "model": llm["model"],
            "model_version": response.model_version,
            "temperature": TEMPERATURE,
            "thinking_level": llm["thinking_level"],
            "usage": response.usage_metadata.model_dump(),
            "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
            "response_text": response.text,
        }
        CACHE_DIRECTORY.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache_entry, ensure_ascii=False), encoding="utf-8")

    cache_entry = json.loads(cache_path.read_text(encoding="utf-8"))
    json.loads(cache_entry["response_text"])   # a truncated answer raises on the replay as well
    return cache_entry


@functools.cache
def gemini_client() -> genai.Client:
    """The API client, created on first use"""
    load_dotenv(ROOT / ".env")
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options={"retry_options": RETRY_OPTIONS})
