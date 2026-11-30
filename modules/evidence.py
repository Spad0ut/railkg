"""Evidence retrieval: chunks a document into units, ranks its sections per retrieval need in the document language, bundles them"""

import bm25s
import yaml
from docling.chunking import HybridChunker
from docling_core.types.doc import DoclingDocument
from sentence_transformers import SentenceTransformer

from modules.config import ROOT

EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"   # cross-lingual retrieval
RRF_K = 60
RRF_WEIGHTS = {"semantic": 1.0, "bm25": 1.0, "routing": 0.5}
TOP_SECTIONS = 10

CHUNKER = HybridChunker()
EMBEDDER = SentenceTransformer(EMBEDDING_MODEL)
# semantic, bm25 and heading-routing query per retrieval need, per document language
RETRIEVAL_QUERIES = yaml.safe_load((ROOT / "scripts" / "mention_extraction" / "retrieval_queries.yaml").read_text(encoding="utf-8"))


def build_bundles(text_record: dict) -> list[dict]:
    """Retained sections in document order, each once and with distinct text, with their complete unit list"""

    units = build_units(text_record)
    retained = select_sections(units, RETRIEVAL_QUERIES[text_record["language"]])

    bundles = []
    seen_texts = set()
    for section in dict.fromkeys(unit["section"] for unit in units):
        if section not in retained:
            continue
        section_units = [unit for unit in units if unit["section"] == section]
        text = "\n".join(unit["text"] for unit in section_units)
        collapsed_text = " ".join(text.split())
        if collapsed_text in seen_texts:
            continue
        seen_texts.add(collapsed_text)
        bundles.append({"section": section, "units": section_units})
    return bundles


def build_units(text_record: dict) -> list[dict]:
    """Chunker units of the document structure, with section key and provenance"""

    document = DoclingDocument.model_validate(text_record["structure"])

    units = []
    for chunk in CHUNKER.chunk(document):
        if all(item.label.value == "document_index" for item in chunk.meta.doc_items):
            continue
        units.append({"section": " ".join(" ".join(chunk.meta.headings or []).split()),
                      "page": min(prov.page_no for item in chunk.meta.doc_items for prov in item.prov),
                      "text": chunk.text,
                      "context_text": CHUNKER.contextualize(chunk)})
    return units


def select_sections(units: list[dict], queries_per_need: dict) -> set[str]:
    """Section keys retained: the top TOP_SECTIONS of the weighted-RRF ranking of every retrieval need"""

    sections = list(dict.fromkeys(unit["section"] for unit in units))
    unit_embeddings = EMBEDDER.encode([unit["context_text"] for unit in units])
    unit_index = bm25s.BM25()
    unit_index.index(bm25s.tokenize([unit["text"] for unit in units], show_progress=False), show_progress=False)
    routing_index = bm25s.BM25()
    routing_index.index(bm25s.tokenize(sections, show_progress=False), show_progress=False)

    retained = set()
    for queries in queries_per_need.values():
        query_embedding = EMBEDDER.encode(queries["semantic"])
        cosines = EMBEDDER.similarity(query_embedding, unit_embeddings)[0].tolist()
        semantic = ranked_sections_by_max_unit(units, cosines, positive_only=False)

        bm25_scores = unit_index.get_scores(bm25s.tokenize(queries["bm25"], show_progress=False, return_ids=False)[0]).tolist()
        bm25_ranked = ranked_sections_by_max_unit(units, bm25_scores, positive_only=True)

        routing_scores = routing_index.get_scores(bm25s.tokenize(queries["routing"], show_progress=False, return_ids=False)[0]).tolist()
        routing = [section for score, section in sorted(zip(routing_scores, sections), key=lambda pair: -pair[0]) if score > 0]

        fused = {}
        for component, ranking in {"semantic": semantic, "bm25": bm25_ranked, "routing": routing}.items():
            for rank, section in enumerate(ranking, 1):
                fused[section] = fused.get(section, 0.0) + RRF_WEIGHTS[component] / (RRF_K + rank)
        retained.update(sorted(fused, key=lambda section: -fused[section])[:TOP_SECTIONS])
    return retained


def ranked_sections_by_max_unit(units: list[dict], scores: list[float], positive_only: bool) -> list[str]:
    """Sections ordered by their best unit score"""

    best = {}
    for unit, score in zip(units, scores):
        if positive_only and score <= 0:
            continue
        best[unit["section"]] = max(best.get(unit["section"], score), score)
    return sorted(best, key=lambda section: -best[section])
