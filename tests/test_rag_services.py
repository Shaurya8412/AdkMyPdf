import pytest

from app.services import rag_service


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Fact [1].", [1]),
        ("Fact 【2】.", [2]),
        ("Fact 【3†L5-L9】.", [3]),
        ("Facts [1, 2] and 【2】.", [1, 2]),
        ("Facts [2][1].", [2, 1]),
    ],
)
def test_citation_styles_are_recognized(raw, expected):
    answer, grounded, cited, note = rag_service.interpret(raw, 3)
    assert grounded is True and cited == expected and note is None
    assert answer == raw


@pytest.mark.parametrize("raw", ["No citation.", "Ghost [7].", "Ghost 【7】.", "Year [2024a]."])
def test_missing_or_out_of_range_citations_are_not_grounded(raw):
    _, grounded, cited, note = rag_service.interpret(raw, 3)
    assert grounded is False and cited == [] and note == rag_service.UNVERIFIED_NOTE


def test_marker_wins_over_everything():
    answer, grounded, cited, _ = rag_service.interpret(
        f"{rag_service.NO_EVIDENCE_MARKER} [1]", 3
    )
    assert answer == rag_service.NO_EVIDENCE_ANSWER and grounded is False and cited == []