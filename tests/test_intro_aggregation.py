"""Exact aggregation, reference ranks and the boundary between whole blocks and free quotes."""

import pytest

from publication_review.aggregation import summarize
from publication_review.model import INTRO, Evidence, EvidenceError
from publication_review.references import standing
from publication_review.render import score_text
from publication_review.review import selected_citations
from publication_review.source import prepare


def test_half_ticks_boundary_and_earliest_tied_medoid():
    scores = [[3, 1.5, 2.5, 2], [2, 2, 2, 2], [2, 2, 2, 2], [2, 2, 2, 2.5]]
    agg, total, items = summarize(scores, INTRO)
    assert total == 8.375
    assert [items[d]["score"] for d in INTRO] == [2.25, 1.875, 2.125, 2.125]
    assert agg["run_totals"] == [9, 8, 8, 8.5]
    assert (agg["medoid_run"], agg["medoid_total"], agg["total_min"], agg["total_max"]) == (2, 8, 8, 9)
    # Range 1 entirely above the cutoff; range 0.5 across it; two stable ranges.
    assert agg["boundary_dimensions"] == ["advance", "mechanism"]
    assert [items[d]["boundary_warning"] for d in INTRO] == [True, True, False, False]
    assert agg["below_two_count"] == 1


def test_three_valid_slots_keep_precision_and_original_positions():
    scores = [[2, 2.5, 2, 2], None, [2.5, 2, 2, 2], [2, 2, 2, 2]]
    agg, total, items = summarize(scores, INTRO)
    assert agg["medoid_run"] == 4 and agg["valid_runs"] == 3 and agg["below_two_count"] == 0
    assert agg["run_totals"] == [8.5, None, 8.5, 8]
    assert items["advance"]["run_scores"] == [2, None, 2.5, 2]
    assert items["advance"]["score"] == items["mechanism"]["score"] == 2.1667
    assert total == 8.3333


@pytest.mark.parametrize(("value", "text", "below", "tied"), [
    (0, "0", 0, 1), (8, "8", 1, 3), (8.125, "8.13", 4, 0),
    (8.3333, "8.33", 4, 0), (8.5, "8.5", 4, 2), (16, "16", 6, 1),
])
def test_fractional_standing_and_display(value, text, below, tied):
    hist = [0] * 33
    hist[0], hist[16], hist[17], hist[32] = 1, 3, 2, 1
    assert standing(value, {"total_histogram": hist}) == (below, tied, 7)
    assert score_text(value) == text
    assert [score_text(n) for n in (2.25, 2.1667)] == ["2.25", "2.17"]


@pytest.mark.parametrize("marker", ["[URL]", "[redacted]"])
def test_redaction_exception_only_for_substantive_unique_intro_blocks(marker):
    text = f"我们在限定条件下核对了结果，材料位于 {marker}。"
    source = prepare({"introduction": text}, "intro")
    ev = Evidence()
    [citation], positions = selected_citations(source, source.intro, [1], ev)
    assert positions == [1] and citation["quote"] == text
    assert (citation["start"], citation["end"]) == (0, len(text)) and ev.text_count == 1
    for quote in (marker, "… " + marker + "！！"):
        masked = prepare({"introduction": quote}, "intro")
        with pytest.raises(EvidenceError, match="脱敏替换符"):
            selected_citations(masked, masked.intro, [1], Evidence())
    for key, quote, expandable, full in [
        ("I0001", text, False, False), ("B0001", text, False, True),
        ("I0001", marker, False, True), ("I0001", text, True, True),
    ]:
        with pytest.raises(EvidenceError, match="脱敏替换符"):
            Evidence().locate({key: text}, key, quote, expand=expandable, allow_redacted_block=full)
    with pytest.raises(EvidenceError, match="相同原文"):
        Evidence().locate({"I0001": text, "I0002": text}, "I0001", text, allow_redacted_block=True)
