"""Tests for HTML table extraction and empty/image table handling."""

import logging
from pathlib import Path
from typing import Any

import pytest

from autocorpus.config import DefaultConfig
from autocorpus.html import _merge_tables_with_empty_tables, process_html_article


def test_image_tables_in_main_text_warn_and_keep_html_tables(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Image-only tables should log a warning without breaking HTML table extraction."""
    html_file = tmp_path / "PMC1557646.html"
    html_file.write_text(
        """
        <html>
          <body>
            <h1>Example Article With Image Tables</h1>
            <section class="body main-article-body">
              <section id="S1">
                <h2 class="pmc_sec_title">Results</h2>
                <p>Some results text.</p>
                <section class="tw xbox font-sm" id="T1">
                  <h4 class="obj_head">Table 1.</h4>
                  <div class="caption"><p>Image table caption</p></div>
                  <img src="table1.jpg" alt="Table 1 image" />
                </section>
                <section class="tw xbox font-sm" id="T2">
                  <h4 class="obj_head">Table 2.</h4>
                  <div class="caption"><p>Real HTML table</p></div>
                  <table>
                    <thead><tr><th>Col A</th><th>Col B</th></tr></thead>
                    <tbody><tr><td>1</td><td>2</td></tr></tbody>
                  </table>
                </section>
                <section class="tw xbox font-sm" id="T3">
                  <h4 class="obj_head">Table 3.</h4>
                  <img src="table3.jpg" alt="Table 3 image" />
                </section>
              </section>
            </section>
          </body>
        </html>
        """,
        encoding="utf-8",
    )

    with caplog.at_level(logging.WARNING, logger="autocorpus"):
        main_text, _abbreviations, tables = process_html_article(
            DefaultConfig.PMC.load_config(), html_file
        )

    assert main_text["title"] == "Example Article With Image Tables"
    assert len(tables["documents"]) == 1

    table_doc = tables["documents"][0]
    titles = [
        p["text"]
        for p in table_doc["passages"]
        if p["infons"].get("section_title_1") == "table_title"
    ]
    assert titles == ["Table 2."]

    warning_messages = [r.message for r in caplog.records]
    assert any("Table 1." in msg for msg in warning_messages)
    assert any("Table 3." in msg for msg in warning_messages)
    assert not any("Table 2." in msg for msg in warning_messages)


def test_merge_empty_tables_updates_linked_table_metadata(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Empty table stubs with list titles merge title, caption, and footer properly."""
    documents: list[dict[str, Any]] = [
        {
            "id": "1",
            "passages": [
                {
                    "offset": 0,
                    "infons": {
                        "section_title_1": "table_title",
                        "iao_name_1": "document title",
                        "iao_id_1": "IAO:0000305",
                    },
                    "text": "",
                }
            ],
        }
    ]
    empty_tables: list[dict[str, Any]] = [
        {
            "title": ["Table 1. Summary"],
            "caption": ["Summary caption"],
            "footer": ["Summary footer"],
        },
        {
            "title": "",
            "caption": "",
            "footer": "",
        },
    ]

    with caplog.at_level(logging.WARNING, logger="autocorpus"):
        merged = _merge_tables_with_empty_tables(documents, empty_tables)

    passages = merged[0]["passages"]
    assert isinstance(passages, list)
    by_section = {p["infons"]["section_title_1"]: p["text"] for p in passages}
    assert by_section["table_title"] == "Table 1. Summary"
    assert by_section["table_caption"] == "Summary caption"
    assert by_section["table_footer"] == "Summary footer"

    assert any("Untitled table" in r.message for r in caplog.records)
