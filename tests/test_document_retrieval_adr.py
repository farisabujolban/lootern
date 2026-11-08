from pathlib import Path


def test_chroma_adr_names_native_client_in_decision():
    adr = (
        Path(__file__).resolve().parents[1]
        / "docs/decisions/015-use-chroma-for-document-retrieval.md"
    )
    decision = adr.read_text(encoding="utf-8").split("## Decision\n", 1)[1]
    decision = decision.split("\n## ", 1)[0]

    assert "chromadb.HttpClient" in decision, (
        "ADR 015 should name Chroma's native HTTP client in the decision."
    )
    assert "LangChain's Chroma" not in decision
