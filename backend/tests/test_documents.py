import pytest

from backend.database import DATA, DOCUMENTS


def test_list_sections(client):
    wording = client.get("/api/documents/policy_wording/sections").json()
    assert len(wording) == 12
    assert wording[0] == {
        "document": "policy_wording",
        "number": 1,
        "title": "Your plan",
    }
    assert wording[-1]["title"] == "Definitions"
    manual = client.get("/api/documents/claims_manual/sections").json()
    titles = {section["number"]: section["title"] for section in manual}
    assert len(titles) == 14
    assert titles[9] == "Repeat claims"
    assert titles[10] == "Meals without receipts"


def test_read_section(client):
    section = client.get("/api/documents/claims_manual/sections/9").json()
    assert section["title"] == "Repeat claims"
    assert section["text"].startswith(
        "Before deciding any claim, check the customer's claim history"
    )
    assert section["text"].endswith("no reason to look harder at the later one.")


def test_search_finds_a_note_inside_a_section(client):
    results = client.get("/api/search", params={"query": "wild animal"}).json()
    assert [(r["document"], r["number"]) for r in results] == [("claims_manual", 7)]
    assert len(results[0]["lines"]) == 1
    assert results[0]["lines"][0].startswith("**Wild animals.**")


def test_search_matches_titles_and_needs_every_word(client):
    results = client.get("/api/search", params={"query": "Receipts MEALS"}).json()
    assert ("claims_manual", 10) in [(r["document"], r["number"]) for r in results]
    none = client.get("/api/search", params={"query": "wild giraffe submarine"})
    assert none.json() == []


@pytest.mark.parametrize(
    "path",
    [
        "/api/documents/brochure/sections",
        "/api/documents/claims_manual/sections/99",
        "/api/documents/brochure/sections/1",
    ],
)
def test_unknown_documents_and_sections(client, path):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("query", ["", "   "])
def test_search_needs_a_query(client, query):
    assert client.get("/api/search", params={"query": query}).status_code == 422


@pytest.mark.parametrize("document", DOCUMENTS)
def test_sections_hold_every_line_under_the_headings(client, document):
    text = (DATA / f"{document}.md").read_text(encoding="utf-8")
    body = text[text.index("\n## ") :]
    joined = "".join(
        f"\n## {s['number']}. {s['title']}\n"
        + client.get(f"/api/documents/{document}/sections/{s['number']}").json()["text"]
        for s in client.get(f"/api/documents/{document}/sections").json()
    )
    lines = [line for line in body.splitlines() if line.strip()]
    assert lines == [line for line in joined.splitlines() if line.strip()]


def test_instructions_are_the_two_files(client):
    instructions = client.get("/api/instructions").json()
    assert set(instructions) == {"queue", "claim"}
    assert "list_sections" in instructions["claim"]
    assert "work_claim" in instructions["queue"]
