"""Text extraction: converts report PDFs to plain text and document structure via Docling"""

import argparse
import json
import os

os.environ.setdefault("TORCHDYNAMO_DISABLE", "1")  # torch.compile needs a C++ compiler

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from lingua import LanguageDetectorBuilder

from modules.config import INTERIM, RAW
from modules.manifest import read_manifest, update_status


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    force = parser.parse_args().force

    output_dir = INTERIM / "text"
    output_dir.mkdir(parents=True, exist_ok=True)
    pipeline_options = PdfPipelineOptions(do_ocr=False)
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)})
    detector = LanguageDetectorBuilder.from_all_languages().build()
    for row in read_manifest():
        if row["status"] != "downloaded":
            continue
        output_path = output_dir / f"{row['doc_id']}.json"
        if output_path.exists() and not force:
            print(f"exists, skipping: {output_path}")
            continue
        result = converter.convert(RAW / "reports" / f"{row['doc_id']}.pdf")
        text = result.document.export_to_text()
        if not text:
            update_status(row["doc_id"], "needs_ocr")
            print(f"{row['doc_id']}: empty text, marked needs_ocr")
            continue
        language = detector.detect_language_of(text).iso_code_639_1.name.lower()
        record = {"doc_id": row["doc_id"], "language": language, "text": text,
                  "structure": result.document.export_to_dict()}
        output_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{row['doc_id']}: {len(text)} chars, {language} -> {output_path}")


if __name__ == "__main__":
    main()
