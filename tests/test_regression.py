"""Primary build test script used for regression testing between AC output versions."""

import difflib
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from autocorpus.config import DefaultConfig
from autocorpus.file_processing import process_file

from .conftest import DATA_PATH


def _get_html_test_data_paths(subfolder: str):
    """Return paths to HTML test data files with appropriate DefaultConfig."""
    HTML_DATA_PATH = DATA_PATH / subfolder / "html"
    if not HTML_DATA_PATH.exists():
        return []

    for dir_name in os.listdir(HTML_DATA_PATH):
        dir_path = HTML_DATA_PATH / dir_name
        if dir_path.is_dir():
            # Assume the folder name corresponds to a DefaultConfig
            config = getattr(DefaultConfig, dir_name).load_config()

            for file_path in dir_path.glob("*.html"):
                # The reason for converting the path to a string is so that we get the
                # file path in the test name (paths don't work for some reason)
                yield (str(file_path.relative_to(DATA_PATH)), config)


_private_test_data = list(_get_html_test_data_paths("private"))


@pytest.mark.parametrize(
    "input_file,config",
    _get_html_test_data_paths("public"),
)
def test_regression_html_public(
    data_path: Path, input_file: str, config: dict[str, Any]
) -> None:
    """Regression test for public HTML data."""
    _run_html_regression_test(data_path, input_file, config)


@pytest.mark.skipif(not _private_test_data, reason="Private test data not checked out")
@pytest.mark.parametrize("input_file,config", _private_test_data)
def test_regression_html_private(
    data_path: Path, input_file: str, config: dict[str, Any]
) -> None:
    """Regression test for private HTML data."""
    _run_html_regression_test(data_path, input_file, config)


def _run_html_regression_test(
    data_path: Path, input_file: str, config: dict[str, Any]
) -> None:
    file_path = data_path / input_file
    with open(
        str(file_path).replace(".html", "_abbreviations.json"), encoding="utf-8"
    ) as f:
        expected_abbreviations = json.load(f)
    with open(
        str(file_path).replace(".html", "_bioc.json"),
        encoding="utf-8",
    ) as f:
        expected_bioc = json.load(f)
    try:
        with open(
            str(file_path).replace(".html", "_tables.json"),
            encoding="utf-8",
        ) as f:
            expected_tables = json.load(f)
    except FileNotFoundError:
        expected_tables = {}

    auto_corpus = process_file(config=config, file_path=file_path)
    abbreviations = auto_corpus.abbreviations
    bioc = auto_corpus.to_bioc().to_dict()
    tables = auto_corpus.tables

    _make_reproducible(
        abbreviations,
        expected_abbreviations,
        bioc,
        expected_bioc,
        tables,
        expected_tables,
    )
    assert abbreviations == expected_abbreviations
    assert bioc == expected_bioc
    if auto_corpus.has_tables:
        assert tables == expected_tables
    else:
        assert not expected_tables


@pytest.mark.parametrize("input_file", [("PMC/xml/PMC8885717.xml")])
def test_xml(data_path: Path, input_file: str) -> None:
    """A regression test for the xml autoCORPus function."""
    from autocorpus.parse_xml import convert_xml_to_json

    pmc_example_path = data_path / input_file
    with open(
        str(pmc_example_path).replace(".xml", "_bioc.json"),
        encoding="utf-8",
    ) as f:
        expected_bioc = json.load(f)

    bioc = convert_xml_to_json(pmc_example_path)
    # Only remove date because XML doesn't have an "inputfile" field.
    bioc.pop("date")
    expected_bioc.pop("date")

    assert bioc == expected_bioc


@pytest.mark.skip_ci_macos
@pytest.mark.parametrize(
    "input_file, config",
    [
        ("Supplementary/PDF/tp-10-08-2123-coif.pdf", DefaultConfig.PMC.load_config()),
    ],
)
def test_pdf_to_bioc(data_path: Path, input_file: str, config: dict[str, Any]) -> None:
    """Test the conversion of a PDF file to a BioC format."""
    pdf_path = data_path / input_file
    expected_output_path = pdf_path.parent / "Expected Output" / pdf_path.name
    with open(
        str(expected_output_path).replace(".pdf", ".pdf_bioc.json"),
        encoding="utf-8",
    ) as f:
        expected_bioc = json.load(f)

    with open(
        str(expected_output_path).replace(".pdf", ".pdf_tables.json"),
        encoding="utf-8",
    ) as f:
        expected_tables = json.load(f)

    auto_corpus = process_file(config=config, file_path=pdf_path)

    new_bioc = auto_corpus.main_text
    new_tables = auto_corpus.tables

    _make_reproducible(new_bioc, expected_bioc, new_tables, expected_tables)

    assert new_bioc == expected_bioc
    # Table structure is detected by an ML model whose output can vary slightly
    # between machines (e.g. a column boundary being placed differently), so
    # compare tables approximately rather than exactly.
    _assert_tables_similar(new_tables, expected_tables)


@pytest.mark.skip_ci_macos
@pytest.mark.skip_ci_windows
@pytest.mark.parametrize(
    "input_file, config, has_tables",
    [
        ("Supplementary/Word/mmc1.doc", DefaultConfig.PMC.load_config(), False),
    ],
)
def test_word_to_bioc(
    data_path: Path,
    input_file: str,
    config: dict[str, Any],
    has_tables: bool,
    tmp_path: Path,
) -> None:
    """Test the conversion of a doc file to a BioC format using a temp directory."""
    # Original file locations
    original_doc_path = data_path / input_file
    expected_output_path = (
        original_doc_path.parent / "Expected Output" / original_doc_path.name
    )

    # Copy the input doc file to the temp directory
    temp_input_dir = tmp_path / "input"
    temp_input_dir.mkdir()
    temp_doc_path = temp_input_dir / original_doc_path.name
    shutil.copy(original_doc_path, temp_doc_path)

    # Load expected BioC output
    with open(
        str(expected_output_path).replace(".doc", ".doc_bioc.json"),
        encoding="utf-8",
    ) as f:
        expected_bioc = json.load(f)

    auto_corpus = process_file(config=config, file_path=temp_doc_path)

    new_bioc = auto_corpus.main_text

    _make_reproducible(new_bioc, expected_bioc)

    assert new_bioc == expected_bioc


@pytest.mark.parametrize(
    "input_file, config",
    [
        ("Supplementary/Excel/Data_Sheet_1.xlsx", DefaultConfig.PMC.load_config()),
    ],
)
def test_spreadsheet_to_bioc(
    data_path: Path,
    input_file: str,
    config: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Test the conversion of a xlsx file to a BioC format using a temp directory."""
    # Original file locations
    original_xlsx_path = data_path / input_file
    expected_output_path = (
        original_xlsx_path.parent / "Expected Output" / original_xlsx_path.name
    )

    # Copy the input doc file to the temp directory
    temp_input_dir = tmp_path / "input"
    temp_input_dir.mkdir()
    temp_doc_path = temp_input_dir / original_xlsx_path.name
    shutil.copy(original_xlsx_path, temp_doc_path)

    # Load expected BioC output
    with open(
        str(expected_output_path).replace(".xlsx", ".xlsx_tables.json"),
        encoding="utf-8",
    ) as f:
        expected_tables = json.load(f)

    auto_corpus = process_file(config=config, file_path=temp_doc_path)

    new_tables = auto_corpus.tables

    _make_reproducible(new_tables, expected_tables)

    assert new_tables == expected_tables


_TABLE_SIMILARITY_THRESHOLD = 0.9
"""Minimum text similarity (0-1) for a table to count as matching."""


def _table_cells(table_doc: dict[str, Any]) -> list[str]:
    """Return the non-empty cell texts of a BioC table document, in reading order."""
    cells: list[str] = []
    for passage in table_doc["passages"]:
        rows = [passage.get("column_headings", [])]
        for section in passage.get("data_section", []):
            rows.extend(section["data_rows"])
        for row in rows:
            cells.extend(c["cell_text"].strip() for c in row if c["cell_text"].strip())
    return cells


def _without_cells(collection: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a BioC table collection with the cell contents removed."""
    stripped = json.loads(json.dumps(collection))
    for doc in stripped.get("documents", []):
        for passage in doc["passages"]:
            passage.pop("column_headings", None)
            passage.pop("data_section", None)
    return stripped


def _assert_tables_similar(actual: dict[str, Any], expected: dict[str, Any]) -> None:
    """Assert that two BioC table collections match, allowing small cell differences.

    Everything except the table cells must match exactly. For each table, the cell
    texts are compared as a whole, so a cell split or merged differently (which
    changes the number of columns) is tolerated as long as the text is similar.
    """
    assert _without_cells(actual) == _without_cells(expected)

    for actual_doc, expected_doc in zip(
        actual.get("documents", []), expected.get("documents", []), strict=True
    ):
        actual_text = " | ".join(_table_cells(actual_doc))
        expected_text = " | ".join(_table_cells(expected_doc))
        similarity = difflib.SequenceMatcher(None, actual_text, expected_text).ratio()
        assert similarity >= _TABLE_SIMILARITY_THRESHOLD, (
            f"Table {expected_doc['id']} differs too much "
            f"(similarity {similarity:.2f}):\n"
            f"  expected: {expected_text}\n"
            f"  actual:   {actual_text}"
        )


def _make_reproducible(*data: dict[str, Any]) -> None:
    """Make output files reproducible by stripping dates and file paths."""
    for d in data:
        d.pop("date", None)
        if docs := d.get("documents", []):
            for doc in docs:
                doc.pop("inputfile", None)
