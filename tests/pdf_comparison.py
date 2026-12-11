"""Approximate comparison of Auto-CORPus PDF output against expected output.

PDF extraction relies on ML models (via marker-pdf), whose output can vary slightly
between machines, e.g. in whitespace, markdown formatting, how text is split into
passages or where a table column boundary falls. An exact comparison makes tests fail
for these harmless differences, so these helpers compare the content instead:

- Main text is compared as a sequence of words, ignoring whitespace, markdown
  symbols, passage boundaries and offsets. It fails if a meaningful fraction of the
  expected words is missing (content lost) or of the actual words is new (content
  added or garbled), or if any run of several consecutive expected words is missing
  (e.g. a sentence dropped), however small a fraction of the text that is.
- Each table is compared by the text of its cells, so a cell split or merged
  differently is tolerated as long as the text is similar.
- Everything else (metadata, passage infons, number of tables) must match exactly.

Each check returns a list of problems (empty if the output matches), with a readable
summary of what differs, rather than relying on pytest's diff of two huge dicts.
"""

import difflib
import json
import re
import unicodedata
from typing import Any

MIN_TEXT_RECALL = 0.98
"""Minimum fraction of expected main-text words that must be present in the output."""

MIN_TEXT_PRECISION = 0.98
"""Minimum fraction of output main-text words that must be present in the expected."""

MAX_MISSING_RUN = 4
"""Maximum number of consecutive expected main-text words allowed to be missing.

ML variation typically changes a word or two (e.g. a misread character or a
hyphenated word), while a longer run of missing words means lost content.
"""

MIN_TABLE_SIMILARITY = 0.9
"""Minimum text similarity (0-1) for a table to count as matching."""

REGENERATE_HINT = (
    "If this change is expected (e.g. after updating marker-pdf), check the new output "
    "is acceptable, then regenerate the expected output with:\n"
    "    poetry run python scripts/regenerate_pdf_expected_output.py"
)

_MAX_SPANS_SHOWN = 10
_MAX_SPAN_CHARS = 200
_HTML_LINE_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
_MARKDOWN_SYMBOLS = re.compile(r"[*_#>`|\\]+")


def normalise_words(text: str) -> list[str]:
    """Split text into words, ignoring whitespace, HTML breaks and markdown symbols."""
    text = unicodedata.normalize("NFKC", text)
    text = _HTML_LINE_BREAK.sub(" ", text)
    return _MARKDOWN_SYMBOLS.sub(" ", text).split()


def _text_words(collection: dict[str, Any]) -> list[str]:
    return [
        word
        for doc in collection.get("documents", [])
        for passage in doc["passages"]
        for word in normalise_words(passage["text"])
    ]


def _text_metadata(collection: dict[str, Any]) -> dict[str, Any]:
    """Return everything except the passage text, offsets and passage boundaries."""
    stripped = json.loads(json.dumps(collection))
    for doc in stripped.get("documents", []):
        # Keep the distinct kinds of passage (infons, annotations etc.) but not how
        # many there are, as that depends on how the text is split into passages
        doc["passages"] = sorted(
            {
                json.dumps(
                    {k: v for k, v in p.items() if k not in ("text", "offset")},
                    sort_keys=True,
                )
                for p in doc["passages"]
            }
        )
    return stripped


def _format_spans(label: str, spans: list[list[str]]) -> list[str]:
    lines = [f"{label} ({len(spans)} places):"]
    for span in spans[:_MAX_SPANS_SHOWN]:
        text = " ".join(span)
        if len(text) > _MAX_SPAN_CHARS:
            text = text[:_MAX_SPAN_CHARS] + "..."
        lines.append(f"    - {text}")
    if len(spans) > _MAX_SPANS_SHOWN:
        lines.append(f"    ... and {len(spans) - _MAX_SPANS_SHOWN} more")
    return lines


def compare_text(actual: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    """Compare main-text BioC collections, returning a list of problems found."""
    if _text_metadata(actual) != _text_metadata(expected):
        return ["Main text metadata (e.g. infons or document structure) differs"]

    expected_words = _text_words(expected)
    actual_words = _text_words(actual)
    matcher = difflib.SequenceMatcher(
        None, expected_words, actual_words, autojunk=False
    )
    matched = sum(block.size for block in matcher.get_matching_blocks())
    recall = matched / len(expected_words) if expected_words else 1.0
    precision = matched / len(actual_words) if actual_words else 1.0

    missing, added = [], []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op in ("replace", "delete"):
            missing.append(expected_words[i1:i2])
        if op in ("replace", "insert"):
            added.append(actual_words[j1:j2])
    longest_missing = max((len(span) for span in missing), default=0)
    if (
        recall >= MIN_TEXT_RECALL
        and precision >= MIN_TEXT_PRECISION
        and longest_missing <= MAX_MISSING_RUN
    ):
        return []

    return [
        "\n".join(
            [
                f"Main text differs too much: {recall:.1%} of expected words found "
                f"(minimum {MIN_TEXT_RECALL:.0%}), {precision:.1%} of output words "
                f"expected (minimum {MIN_TEXT_PRECISION:.0%}), longest run of "
                f"missing words {longest_missing} (maximum {MAX_MISSING_RUN}).",
                *_format_spans("Missing from output", missing),
                *_format_spans("Not in expected output", added),
            ]
        )
    ]


def _table_text(table_doc: dict[str, Any]) -> str:
    """Return the non-empty cell texts of a BioC table document, in reading order."""
    cells: list[str] = []
    for passage in table_doc["passages"]:
        rows = [passage.get("column_headings", [])]
        for section in passage.get("data_section", []):
            rows.extend(section["data_rows"])
        for row in rows:
            for cell in row:
                if words := normalise_words(cell["cell_text"]):
                    cells.append(" ".join(words))
    return " | ".join(cells)


def _table_metadata(collection: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a BioC table collection with the cell contents removed."""
    stripped = json.loads(json.dumps(collection))
    for doc in stripped.get("documents", []):
        for passage in doc["passages"]:
            passage.pop("column_headings", None)
            passage.pop("data_section", None)
    return stripped


def compare_tables(actual: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    """Compare BioC table collections, returning a list of problems found."""
    actual_docs = actual.get("documents", [])
    expected_docs = expected.get("documents", [])
    if len(actual_docs) != len(expected_docs):
        return [f"Found {len(actual_docs)} tables, expected {len(expected_docs)}"]
    if _table_metadata(actual) != _table_metadata(expected):
        return ["Table metadata (e.g. infons or document structure) differs"]

    problems = []
    for actual_doc, expected_doc in zip(actual_docs, expected_docs):
        actual_text = _table_text(actual_doc)
        expected_text = _table_text(expected_doc)
        similarity = difflib.SequenceMatcher(None, actual_text, expected_text).ratio()
        if similarity < MIN_TABLE_SIMILARITY:
            problems.append(
                f"Table {expected_doc['id']} differs too much "
                f"(similarity {similarity:.0%}, minimum {MIN_TABLE_SIMILARITY:.0%}):\n"
                f"    expected: {expected_text}\n"
                f"    actual:   {actual_text}"
            )
    return problems


def _all_words(text: dict[str, Any], tables: dict[str, Any]) -> str:
    """Return all main-text and table words as one space-separated string."""
    words = _text_words(text) + [
        word
        for doc in tables.get("documents", [])
        for word in _table_text(doc).replace(" | ", " ").split()
    ]
    return " ".join(words)


def check_required_phrases(
    actual_text: dict[str, Any],
    actual_tables: dict[str, Any],
    expected_text: dict[str, Any],
    expected_tables: dict[str, Any],
    phrases: list[str],
) -> list[str]:
    """Check that key phrases appear in the output as often as in the expected output.

    The main text and tables are searched together, so content moving between them
    is fine. Use this for short but important content (e.g. a checkbox answer) whose
    loss would be too small to be caught by the approximate comparisons.
    """
    actual_words = _all_words(actual_text, actual_tables)
    expected_words = _all_words(expected_text, expected_tables)
    problems = []
    for phrase in phrases:
        # Match whole words, but allow punctuation directly after the phrase
        needle = re.compile(
            rf"(?<!\S){re.escape(' '.join(normalise_words(phrase)))}(?!\w)"
        )
        expected_count = len(needle.findall(expected_words))
        actual_count = len(needle.findall(actual_words))
        if expected_count == 0:
            problems.append(f"Required phrase not in expected output: {phrase!r}")
        elif actual_count < expected_count:
            problems.append(
                f"Required phrase {phrase!r} found {actual_count} times, "
                f"expected {expected_count}"
            )
    return problems


def assert_pdf_output_similar(
    actual_text: dict[str, Any],
    expected_text: dict[str, Any],
    actual_tables: dict[str, Any],
    expected_tables: dict[str, Any],
    required_phrases: list[str] = [],
) -> None:
    """Assert that PDF output matches the expected output, allowing small differences.

    Args:
        actual_text: Main text BioC collection produced by Auto-CORPus
        expected_text: Expected main text BioC collection
        actual_tables: Tables BioC collection produced by Auto-CORPus
        expected_tables: Expected tables BioC collection
        required_phrases: Key phrases that must appear in the main text or tables at
            least as many times as in the expected output
    """
    problems = (
        compare_text(actual_text, expected_text)
        + compare_tables(actual_tables, expected_tables)
        + check_required_phrases(
            actual_text, actual_tables, expected_text, expected_tables, required_phrases
        )
    )
    if problems:
        raise AssertionError("\n\n".join([*problems, REGENERATE_HINT]))
