import pytest

from backend.database import DATA, DOCUMENTS
from backend.tests.helpers import (
    get_instructions,
    list_sections,
    read_section,
    search_documents,
)


def test_list_sections(client):
    wording = list_sections(client, "policy_wording").json()
    assert len(wording) == 12
    assert wording[0] == {
        "document": "policy_wording",
        "number": 1,
        "title": "Your plan",
    }
    assert wording[-1]["title"] == "Definitions"
    manual = list_sections(client, "claims_manual").json()
    titles = {section["number"]: section["title"] for section in manual}
    assert len(titles) == 14
    assert titles[9] == "Repeat claims"
    assert titles[10] == "Meals without receipts"


def test_read_section(client):
    section = read_section(client, "claims_manual", 9).json()
    assert section["title"] == "Repeat claims"
    assert section["document_title"] == "Claims manual"
    assert section["text"].startswith(
        "Before deciding any claim, check the customer's claim history"
    )
    assert section["text"].endswith("no reason to look harder at the later one.")


def test_search_finds_a_note_inside_a_section(client):
    results = search_documents(client, "wild animal").json()
    assert [(r["document"], r["number"]) for r in results] == [("claims_manual", 7)]
    assert len(results[0]["lines"]) == 1
    assert results[0]["lines"][0].startswith("**Wild animals.**")


def test_search_matches_titles_and_needs_every_word(client):
    results = search_documents(client, "Receipts MEALS").json()
    assert ("claims_manual", 10) in [(r["document"], r["number"]) for r in results]
    none = search_documents(client, "wild giraffe submarine")
    assert none.json() == []


def test_unknown_documents_and_sections(client):
    assert list_sections(client, "brochure").status_code == 422
    assert read_section(client, "brochure", 1).status_code == 422
    assert read_section(client, "claims_manual", 99).status_code == 404


@pytest.mark.parametrize("query", ["", "   "])
def test_search_needs_a_query(client, query):
    assert search_documents(client, query).status_code == 422


@pytest.mark.parametrize("document", DOCUMENTS)
def test_sections_hold_every_line_under_the_headings(client, document):
    text = (DATA / f"{document}.md").read_text(encoding="utf-8")
    body = text[text.index("\n## ") :]
    joined = "".join(
        f"\n## {s['number']}. {s['title']}\n"
        + read_section(client, document, s["number"]).json()["text"]
        for s in list_sections(client, document).json()
    )
    lines = [line for line in body.splitlines() if line.strip()]
    assert lines == [line for line in joined.splitlines() if line.strip()]


def test_instructions_are_the_two_files(client):
    instructions = get_instructions(client).json()
    assert set(instructions) == {"queue", "claim"}
    assert "claims manual" in instructions["claim"]
    assert "work_claim" in instructions["queue"]
