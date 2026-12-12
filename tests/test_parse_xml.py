"""Tests for XML parsing helpers."""

from bs4 import BeautifulSoup, Tag

from autocorpus.parse_xml import try_get_text


def test_try_get_text_returns_tag_text() -> None:
    """Returns text of the matching tag with or without attributes."""
    soup = BeautifulSoup(
        """
        <article>
          <article-id pub-id-type="pmid">12345678</article-id>
          <article-id pub-id-type="doi">10.1234/example</article-id>
          <year>2024</year>
        </article>
        """,
        features="xml",
    )

    assert try_get_text(soup, "article-id", {"pub-id-type": "pmid"}) == "12345678"
    assert try_get_text(soup, "article-id", {"pub-id-type": "doi"}) == "10.1234/example"
    assert try_get_text(soup, "year") == "2024"


def test_try_get_text_returns_empty_string_when_missing() -> None:
    """Returns an empty string when the tag or matching attributes do not exist."""
    soup = BeautifulSoup(
        '<article><article-id pub-id-type="pmid">12345678</article-id></article>',
        features="xml",
    )

    assert try_get_text(soup, "missing-tag") == ""
    assert try_get_text(soup, "article-id", {"pub-id-type": "pmcid"}) == ""


def test_try_get_text_works_on_nested_tag() -> None:
    """Accepts a nested BeautifulSoup Tag object as well as a root BeautifulSoup."""
    soup = BeautifulSoup(
        "<ref><person-group><name><given-names>Jane</given-names></name></person-group></ref>",
        features="xml",
    )
    name_tag = soup.find("name")
    assert isinstance(name_tag, Tag)
    assert try_get_text(name_tag, "given-names") == "Jane"
    assert try_get_text(name_tag, "surname") == ""
