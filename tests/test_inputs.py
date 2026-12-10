import io
import json
from pathlib import Path
from urllib.error import HTTPError

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from publication_review import review
from publication_review.__main__ import main
from publication_review.inputs import document_url, load_input, sectioned_text
from publication_review.source import prepare


def pdf_bytes(lines):
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    face = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): face})}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        (
            "BT /F1 11 Tf 12 TL 45 745 Td "
            + " ".join(f"({line}) Tj T*" for line in lines)
            + " ET"
        ).encode()
    )
    page[NameObject("/Contents")] = writer._add_object(stream)
    writer.add_metadata({"/Author": "Nina Example"})
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def pdf():
    return pdf_bytes(
        [
            "Anonymous comparison of recorders",
            "Nina Example",
            "nina@example.com",
            "1 Introduction",
            "The two recorders have different precision under low light and we measure their errors.",
            "2 Methods",
            "Two sensors observed the same calibrated target during independent exposures.",
            "3 Results",
            "3.1 Low light",
            "The lower noise instrument recorded fewer outliers in these trials.",
            "4 Discussion",
            "The result applies to instruments with the same readout mode.",
            "Acknowledgments",
            "We thank Private Person.",
            "References",
            "Private Bibliography.",
        ]
    )


SETUP = (
    "Consider a finite path with each internal vertex incident to exactly two edges."
)
STATEMENT = "Theorem 1. Every nontrivial finite path has exactly two endpoints."
ARGUMENT = "Following the edges in order visits every internal vertex twice and each terminal vertex once."


def test_theory_pdf_with_separate_proof_heading(tmp_path):
    path = tmp_path / "theory.pdf"
    path.write_bytes(
        pdf_bytes(
            [
                "1 Introduction",
                "We determine the number of endpoints by counting incidences along a finite path.",
                "2 Preliminaries",
                SETUP,
                "3 Ladders",
                STATEMENT,
                "4 Proof of Theorem 1",
                ARGUMENT,
                "This completes the proof.",
            ]
        )
    )
    paper = load_input(path, "full", tmp_path, True)
    full = prepare(paper, "full")
    assert full.body_check["completeness"] == full.body_check["anonymity"] == "screened"
    assert (full.ident, full.intro) == (
        prepare(paper, "intro").ident,
        {"I0001": paper["introduction"]},
    )
    assert ARGUMENT in "\n".join(full.body.values())
    assert prepare(paper, "full", "strict").intro_check["anonymity"] == "blocked"


def test_theory_with_bibliography_checks_original_identity():
    paper = {
        "introduction": SETUP,
        "body": [
            {"section": "Preliminaries", "text": SETUP},
            {"section": "Ladders", "text": STATEMENT + "\nProof. " + ARGUMENT + " ⊓⊔"},
            {
                "section": "Ladders",
                "text": "The construction also covers a path with a single edge.",
            },
            {"section": "References", "text": "Correspondence: author@example.com"},
        ],
    }
    author = prepare(paper, "full")
    strict = prepare(paper, "full", "strict")
    assert (
        author.body_check["completeness"]
        == strict.body_check["completeness"]
        == "screened"
    )
    assert (
        author.body_check["anonymity"] == strict.intro_check["anonymity"] == "screened"
    )
    assert strict.body_check["anonymity"] == "blocked"
    assert author.body == strict.body and len(author.body) == 3


@pytest.mark.parametrize(
    "material",
    [
        [("Proof Outline", "We will give the proof of Theorem 1 in the full version.")],
        [
            ("Ladders", STATEMENT),
            ("Proof Outline", "The argument continues in a separate document."),
        ],
        [
            (
                "Ladders",
                STATEMENT
                + "\nProof. See the appendix for a full proof and a discussion of all boundary cases. □",
            )
        ],
        [("Ladders", STATEMENT + "\nProof. " + ARGUMENT)],
        [("Ladders", STATEMENT + "\nProof. □")],
        [
            (
                "Ladders",
                STATEMENT
                + "\nProof. "
                + ARGUMENT
                + " □\nTheorem 2. For the general case we still need to",
            )
        ],
        [
            ("Background", STATEMENT + "\nProof. " + ARGUMENT + " ∎"),
            ("References", "Earlier work."),
        ],
        [("Ladders", STATEMENT), ("References", "Proof. " + ARGUMENT + " ∎")],
        [("Ladders", STATEMENT + "\nProof. " + ARGUMENT + " Q.E.D."), ("Data", "")],
    ],
)
def test_incomplete_theory_material_is_withheld(material):
    rows = [("Preliminaries", SETUP), *material]
    paper = {
        "introduction": SETUP,
        "paper_type": "theory",
        "body": [{"section": section, "text": text} for section, text in rows],
    }
    source = prepare(paper, "full")
    assert source.intro_check["completeness"] == "screened"
    assert source.body_check["completeness"] == "blocked"


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("arXiv:2301.01234v2", "https://arxiv.org/pdf/2301.01234v2"),
        (
            "https://arxiv.org/abs/math.GT/0309136v1",
            "https://arxiv.org/pdf/math.GT/0309136v1",
        ),
        (
            "https://arxiv.org/pdf/2301.01234v2.pdf",
            "https://arxiv.org/pdf/2301.01234v2",
        ),
        (
            "https://openreview.net/forum?id=Bkg6RiCqY7&noteId=irrelevant",
            "https://openreview.net/pdf?id=Bkg6RiCqY7",
        ),
        ("openreview:Bkg6RiCqY7", "https://openreview.net/pdf?id=Bkg6RiCqY7"),
        ("Bkg6RiCqY7", "https://openreview.net/pdf?id=Bkg6RiCqY7"),
        (
            "https://papers.example.com/file.pdf?version=2",
            "https://papers.example.com/file.pdf?version=2",
        ),
    ],
)
def test_pdf_sources_and_document_cache(tmp_path, pdf, monkeypatch, source, target):
    calls = []

    def fetch(url):
        calls.append(url)
        return pdf, "application/pdf"

    monkeypatch.setattr("publication_review.inputs.fetch", fetch)
    local = tmp_path / "paper.pdf"
    local.write_bytes(pdf)
    parsed = load_input(source, "full", tmp_path, False)
    assert (
        parsed
        == load_input(source, "full", tmp_path, True)
        == load_input(local, "full", tmp_path, True)
    )
    assert calls == [target]
    clean = prepare(parsed, "full")
    assert (
        clean.intro_check["anonymity"] == clean.body_check["completeness"] == "screened"
    )
    assert any("Results / Low light" == value for value in clean.sections.values())
    assert not any(
        word in str([clean.intro, clean.sections, clean.body])
        for word in ("Example", "Private", "@")
    )
    assert prepare(parsed, "full", "strict").intro_check["anonymity"] == "blocked"


def test_text_paths_raw_json_and_missing_pdf(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    text = "We measure sensor drift with a held-out reference probe in two rooms."
    inputs = [text, {"introduction": text}]
    for name, data in (
        ("intro.txt", text),
        ("paper.md", "# Introduction\n" + text),
        ("input.json", json.dumps(inputs[1])),
    ):
        Path(name).write_text(data)
        inputs.append(Path(name))
    assert (
        len(
            {
                review(value, offline=True, cache=tmp_path)["source_id"]
                for value in inputs
            }
        )
        == 1
    )
    assert main(["missing.pdf"]) == 2
    with pytest.raises(ValueError):
        document_url("https://openreview.net/forum?id=first&id=second")


def test_cli_requires_manuscript(capsys):
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "manuscript" in error and "[manuscript]" not in error


@pytest.mark.parametrize(
    "option",
    [
        ["--mode", "full"],
        ["--anonymity", "strict"],
        ["--transport", "batch"],
        ["--cache", "cache"],
        ["--offline"],
        ["--input"],
    ],
)
def test_cli_rejects_removed_options(option, capsys):
    with pytest.raises(SystemExit) as exc:
        main([*option, "paper.md"])
    assert exc.value.code == 2
    assert option[0] in capsys.readouterr().err


def test_provider_access_denied_and_unreadable_pdf(tmp_path, monkeypatch):
    class Denied:
        def open(self, req, timeout):
            raise HTTPError(req.full_url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(
        "publication_review.inputs.build_opener", lambda *args: Denied()
    )
    with pytest.raises(ValueError, match="403"):
        review("openreview:Bkg6RiCqY7", cache=tmp_path)
    with pytest.raises(ValueError, match="离线缓存"):
        review("openreview:Bkg6RiCqY7", cache=tmp_path, offline=True)
    pdf = PdfWriter()
    pdf.add_blank_page(100, 100)
    paper = tmp_path / "scan.pdf"
    pdf.write(paper)
    with pytest.raises(ValueError, match="OCR"):
        review(paper, offline=True)


def test_nested_private_sections_and_anonymous_front():
    text = "# Anonymous Authors\n## Introduction\nWe compare two sensors by estimating offsets on unseen days.\n## Results\nWe report the results for two separate cohorts of instruments.\n## Conclusion\nThe instruments agreed on an independent set of measurements.\n## References\n### Books\nPrivate Bibliography.\n## Appendix\nMore data."
    p = sectioned_text(text, "full")
    assert prepare(p, "full", "strict").intro_check["anonymity"] == "screened"
    assert "Private" not in str(prepare(p, "full").body)
    assert "More data." in str(prepare(p, "full").body)


def test_declared_chinese_identity_and_inline_json(tmp_path):
    manuscript = {
        "introduction": "我们与示例大学的团队使用两个记录仪独立采样来衡量在自然光下的波动。两个设备在低光照环境中的差异明显高于预期。",
        "known_identities": ["示例大学"],
    }
    assert "示例大学" not in str(prepare(manuscript, "intro").intro)
    assert prepare(manuscript, "intro", "strict").intro_check["anonymity"] == "blocked"
    assert load_input(json.dumps(manuscript), "intro", tmp_path, True) == manuscript
