"""Regenerate the expected output files for the PDF regression test.

The PDF test compares Auto-CORPus's output against saved JSON files. Because PDF
extraction relies on ML models (via marker-pdf), the output changes whenever
marker-pdf or its model dependencies are updated, so these files need regenerating
after such an update. Review the resulting diff before committing it.

Usage:
    poetry run python scripts/regenerate_pdf_expected_output.py
"""

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = REPO_ROOT / "tests" / "data" / "Supplementary" / "PDF"
EXPECTED_DIR = PDF_DIR / "Expected Output"


def _write_json(data: dict[str, Any], path: Path) -> None:
    # Match the formatting enforced by the pretty-format-json pre-commit hook
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
        f.write("\n")


def main() -> None:
    """Regenerate expected output for every PDF in the test data folder."""
    from autocorpus.config import DefaultConfig
    from autocorpus.file_processing import process_file

    config = DefaultConfig.PMC.load_config()
    pdf_paths = sorted(PDF_DIR.glob("*.pdf"))
    if not pdf_paths:
        sys.exit(f"No PDF files found in {PDF_DIR}")

    for pdf_path in pdf_paths:
        print(f"Processing {pdf_path.name}...")
        auto_corpus = process_file(config=config, file_path=pdf_path)
        for suffix, data in (
            ("_bioc.json", auto_corpus.main_text),
            ("_tables.json", auto_corpus.tables),
        ):
            out_path = EXPECTED_DIR / f"{pdf_path.name}{suffix}"
            _write_json(data, out_path)
            print(f"  Wrote {out_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
