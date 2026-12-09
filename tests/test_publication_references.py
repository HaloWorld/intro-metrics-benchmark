"""Offline author-facing comparisons, calibration and local evidence controls."""

import json
from copy import deepcopy
from decimal import Decimal
from html.parser import HTMLParser

import pytest

from publication_review import references
from publication_review.archive import sample
from publication_review.batch import BATCH
from publication_review.model import ROOT
from publication_review.render import html_report
from scripts.publication_reference_study import MANIFEST, dev_papers


def test_measured_populations_and_ties():
    data = json.loads(references.PROFILE_PATH.read_bytes())
    profiles = {p["id"]: p for p in references.read_profiles()}
    assert {k: p["n"] for k, p in profiles.items()} == {
        "accepted": 254,
        "rejected": 78,
        "A": 27,
        "B": 29,
        "C": 29,
        "outside": 28,
    }
    assert {p["id"] for p in profiles.values() if p["default_on"]} == {
        "accepted",
        "rejected",
    }
    for p in profiles.values():
        h = p["total_histogram"]
        assert sum(h) == p["n"] and sum(i * n / 2 for i, n in enumerate(h)) / p[
            "n"
        ] == pytest.approx(p["total_mean"], abs=1e-6)
        assert sum(p["dims"]) == pytest.approx(p["total_mean"], abs=3e-6)
    accepted = profiles["accepted"]
    assert references.standing(0, accepted)[0] == 0
    below, tied, n = references.standing(9.5, accepted)
    assert below < 0.9 * n <= below + tied and accepted["total_quantiles"]["90"] == 9.5
    receipt = data["dev_measurement"]
    assert receipt["manifest_sha256"] == MANIFEST and receipt["attempted"] == 120
    assert all(sum(grade.values()) == 30 for grade in receipt["by_group"].values())
    assert BATCH.cost(receipt["usage"]) == Decimal(receipt["usd"])
    assert len(list(dev_papers(ROOT))) == 120


def test_extra_profile_needs_only_configuration(tmp_path, monkeypatch):
    data = json.loads(references.PROFILE_PATH.read_bytes())
    extra = {
        **data["profiles"][2],
        "id": "added-profile",
        "label": "追加参考 <实例>",
        "source_note": "本地测试用同一实测分布",
        "default_on": False,
    }
    extra.pop("total_histogram")
    extra.pop("total_quantiles")
    data["profiles"].append(extra)
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(data))
    monkeypatch.setattr(references, "PROFILE_PATH", path)
    rendered = html_report(sample("6a0e7009"))
    assert (
        'data-profile="added-profile"' in rendered
        and 'id="line-added-profile" class="ref-layer" hidden' in rendered
    )
    assert (
        'id="note-added-profile" hidden' in rendered
        and "追加参考 &lt;实例&gt;" in rendered
    )
    data["profiles"][-1]["id"] = 'bad" onclick="alert(1)'
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        references.read_profiles()


class Elements(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.tags = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


@pytest.mark.parametrize(
    "key,high", [("cebdba6c", True), ("6739e450", False), ("6a0e7009", True)]
)
def test_report_details_summary_and_priority(key, high):
    full = sample(key)
    h = html_report(full)
    tags = Elements(h).tags
    levels = [
        a["data-level"] for tag, a in tags if tag == "article" and "data-level" in a
    ]
    assert levels == sorted(levels, key=("high", "minor", "external", "clear").index)
    urgent = [a["href"] for tag, a in tags if a.get("class") == "priority"]
    assert len(urgent) == int(high)
    if high:
        assert any(
            a.get("id") == urgent[0][1:] and a.get("data-level") == "high"
            for _, a in tags
        )
    assert sum(
        a.get("class") == "drawer citations" and "open" in a for _, a in tags
    ) == levels.count("high")
    assert sum(a.get("aria-current") == "true" for _, a in tags) == 4
    assert len([a for tag, a in tags if tag == "dialog"]) == 1
    assert all(
        "src" not in a and ("href" not in a or a["href"].startswith("#"))
        for tag, a in tags
    )
    assert all(
        x in h
        for x in (
            "I=引言段 · B=正文段",
            "174/192",
            "170/191",
            "6/48",
            "50% 随机",
            "60.8%",
        )
    )
    document = h.split('<details class="audit">')[0].split("<main>")[-1]
    assert not any(
        x in document
        for x in ("编号 V1", "V3", "引言立靶", "Schema v", "tokens", "正文四项")
    )
    short = html_report(sample(key, mode="intro"))
    assert (
        'class="priority"' not in short
        and 'id="body-heading"' not in short
        and 'class="counts"' not in short
    )
    assert 'id="intro-heading"' in short
    no_grade = deepcopy(full)
    no_grade["intro"] = {
        "status": "withheld",
        "reason": "原句无法核对",
        "claim": "",
        "items": None,
        "total": None,
        "paper_type": "unknown",
        "mechanism_tip": "",
    }
    assert 'class="score"' not in html_report(no_grade)
