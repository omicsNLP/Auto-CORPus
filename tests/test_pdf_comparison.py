"""Tests for the approximate comparison of PDF output used in the regression tests."""

import copy
from typing import Any

import pytest

from .pdf_comparison import (
    assert_pdf_output_similar,
    check_required_phrases,
    compare_tables,
    compare_text,
    normalise_words,
)

_INFONS = {"iao_name_1": "supplementary material section", "iao_id_1": "IAO:0000326"}
_SENTENCE = "The quick brown fox jumps over the lazy dog near the river bank."


def _text_collection(*texts: str) -> dict[str, Any]:
    passages = []
    offset = 0
    for text in texts:
        passages.append(
            {
                "offset": offset,
                "infons": dict(_INFONS),
                "text": text,
                "sentences": [],
                "annotations": [],
                "relations": [],
            }
        )
        offset += len(text) + 1
    return {
        "source": "Auto-CORPus (supplementary)",
        "key": "autocorpus_supplementary.key",
        "infons": {},
        "documents": [{"id": "1", "infons": {}, "passages": passages, "relations": []}],
    }


def _table_doc(table_id: str, rows: list[list[str]]) -> dict[str, Any]:
    def cells(row_num: int, row: list[str]) -> list[dict[str, str]]:
        return [
            {"cell_id": f"{table_id}.{row_num}.{i + 1}", "cell_text": text}
            for i, text in enumerate(row)
        ]

    return {
        "id": table_id,
        "infons": {},
        "passages": [
            {
                "offset": 0,
                "infons": {"section_title_1": "table_content"},
                "text": "",
                "column_headings": cells(1, rows[0]),
                "data_section": [
                    {
                        "table_section_title_1": "table_data",
                        "data_rows": [
                            cells(i + 2, row) for i, row in enumerate(rows[1:])
                        ],
                    }
                ],
                "annotations": [],
                "relations": [],
                "sentences": [],
            }
        ],
        "annotations": [],
        "relations": [],
    }


def _tables(*docs: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": "Auto-CORPus (supplementary)",
        "infons": {},
        "documents": list(docs),
    }


_EXPECTED_TEXT = _text_collection(
    "# **Section 1.**",
    *[f"Paragraph {i}. {_SENTENCE}" for i in range(20)],
    "Dr. Smith has nothing to disclose.",
)
_EXPECTED_TABLES = _tables(
    _table_doc("1", [["Are there any relevant conflicts of interest?", "Yes", "✔ No"]]),
    _table_doc("2", [["Name", "Value"], ["alpha", "1"], ["beta", "2"]]),
)


def test_normalise_words():
    """Whitespace, HTML line breaks and markdown symbols are ignored."""
    assert normalise_words("  ## **Bold**\n\n> quoted<br>text<br/>here\t ") == [
        "Bold",
        "quoted",
        "text",
        "here",
    ]


def test_identical_output_matches():
    """Identical output has no problems."""
    assert not compare_text(copy.deepcopy(_EXPECTED_TEXT), _EXPECTED_TEXT)
    assert not compare_tables(copy.deepcopy(_EXPECTED_TABLES), _EXPECTED_TABLES)


def test_text_formatting_and_passage_changes_tolerated():
    """Whitespace, markdown and passage boundary changes don't matter."""
    texts = [p["text"] for p in _EXPECTED_TEXT["documents"][0]["passages"]]
    actual = _text_collection(
        "### Section 1.",  # Different markdown
        texts[1] + "\n\n" + texts[2],  # Two passages merged
        *[t.replace(" ", "  ") for t in texts[3:]],  # Extra whitespace
    )
    assert not compare_text(actual, _EXPECTED_TEXT)


def test_text_small_word_change_tolerated():
    """A misread word or two is tolerated."""
    actual = copy.deepcopy(_EXPECTED_TEXT)
    passage = actual["documents"][0]["passages"][5]
    passage["text"] = passage["text"].replace("brown fox", "hrown f0x")
    assert not compare_text(actual, _EXPECTED_TEXT)


def test_text_dropped_sentence_detected():
    """A dropped sentence fails, even though it is a small fraction of the text."""
    actual = copy.deepcopy(_EXPECTED_TEXT)
    del actual["documents"][0]["passages"][-1]
    [problem] = compare_text(actual, _EXPECTED_TEXT)
    assert "Dr. Smith has nothing to disclose." in problem


def test_text_large_loss_detected():
    """Losing a large fraction of the text fails."""
    actual = copy.deepcopy(_EXPECTED_TEXT)
    passages = actual["documents"][0]["passages"]
    for passage in passages[5:10]:
        passage["text"] = "Paragraph."
    [problem] = compare_text(actual, _EXPECTED_TEXT)
    assert "of expected words found" in problem


def test_text_added_content_detected():
    """Adding a large amount of new text fails."""
    texts = [p["text"] for p in _EXPECTED_TEXT["documents"][0]["passages"]]
    actual = _text_collection(*texts, *["Unexpected extra text here."] * 10)
    [problem] = compare_text(actual, _EXPECTED_TEXT)
    assert "Unexpected extra text here." in problem


def test_text_metadata_change_detected():
    """Changes to metadata such as passage infons fail."""
    actual = copy.deepcopy(_EXPECTED_TEXT)
    actual["documents"][0]["passages"][3]["infons"]["iao_name_1"] = "abstract"
    [problem] = compare_text(actual, _EXPECTED_TEXT)
    assert "metadata" in problem


def test_table_split_cell_tolerated():
    """A cell boundary detected differently (changing the columns) is tolerated."""
    actual = copy.deepcopy(_EXPECTED_TABLES)
    actual["documents"][0] = _table_doc(
        "1", [["Are there any relevant conflicts of interest?", "", "Yes", "✔ No"]]
    )
    assert not compare_tables(actual, _EXPECTED_TABLES)


def test_table_whitespace_tolerated():
    """Whitespace differences in cells are tolerated."""
    actual = copy.deepcopy(_EXPECTED_TABLES)
    cell = actual["documents"][1]["passages"][0]["column_headings"][0]
    cell["cell_text"] = "  Name \n"
    assert not compare_tables(actual, _EXPECTED_TABLES)


def test_table_content_change_detected():
    """A table with substantially different content fails."""
    actual = copy.deepcopy(_EXPECTED_TABLES)
    actual["documents"][1] = _table_doc("2", [["Name", "Value"]])
    [problem] = compare_tables(actual, _EXPECTED_TABLES)
    assert "Table 2 differs too much" in problem


def test_table_missing_detected():
    """A missing table fails."""
    actual = _tables(copy.deepcopy(_EXPECTED_TABLES["documents"][0]))
    assert compare_tables(actual, _EXPECTED_TABLES) == ["Found 1 tables, expected 2"]


def test_required_phrases():
    """Required phrases must occur as often as in the expected output."""
    phrases = ["✔ No", "has nothing to disclose"]
    assert not check_required_phrases(
        _EXPECTED_TEXT, _EXPECTED_TABLES, _EXPECTED_TEXT, _EXPECTED_TABLES, phrases
    )

    # Content moving from a table into the main text is fine
    actual_text = _text_collection(
        *[p["text"] for p in _EXPECTED_TEXT["documents"][0]["passages"]],
        "Are there any relevant conflicts of interest? Yes ✔ No",
    )
    actual_tables = _tables(copy.deepcopy(_EXPECTED_TABLES["documents"][1]))
    assert not check_required_phrases(
        actual_text, actual_tables, _EXPECTED_TEXT, _EXPECTED_TABLES, phrases
    )

    # A lost checkbox tick is detected, though too small for the other checks
    actual_tables = copy.deepcopy(_EXPECTED_TABLES)
    actual_tables["documents"][0]["passages"][0]["column_headings"][2]["cell_text"] = (
        "No"
    )
    assert not compare_tables(actual_tables, _EXPECTED_TABLES)
    assert check_required_phrases(
        _EXPECTED_TEXT, actual_tables, _EXPECTED_TEXT, _EXPECTED_TABLES, phrases
    ) == ["Required phrase '✔ No' found 0 times, expected 1"]


def test_required_phrase_missing_from_expected():
    """A required phrase that isn't in the expected output is reported."""
    [problem] = check_required_phrases(
        _EXPECTED_TEXT, _EXPECTED_TABLES, _EXPECTED_TEXT, _EXPECTED_TABLES, ["absent"]
    )
    assert "not in expected output" in problem


def test_assert_pdf_output_similar():
    """Problems are raised together, with a hint on how to regenerate the output."""
    assert_pdf_output_similar(
        _EXPECTED_TEXT, _EXPECTED_TEXT, _EXPECTED_TABLES, _EXPECTED_TABLES, ["✔ No"]
    )

    actual_text = copy.deepcopy(_EXPECTED_TEXT)
    del actual_text["documents"][0]["passages"][-1]
    with pytest.raises(AssertionError) as excinfo:
        assert_pdf_output_similar(
            actual_text,
            _EXPECTED_TEXT,
            _tables(),
            _EXPECTED_TABLES,
            ["has nothing to disclose"],
        )
    message = str(excinfo.value)
    assert "Main text differs too much" in message
    assert "Found 0 tables, expected 2" in message
    assert "found 0 times, expected 1" in message
    assert "regenerate_pdf_expected_output.py" in message
