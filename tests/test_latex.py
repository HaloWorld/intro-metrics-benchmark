import json
from pathlib import Path
from unittest.mock import patch

import pytest

from publication_review.__main__ import main
from publication_review.inputs import load_input
from publication_review.latex import latex_paper
from publication_review.model import Evidence, EvidenceError
from publication_review.source import prepare

INTRO = "We count the endpoints of finite paths and compare two independent counters."
METHOD = "Each interior vertex contributes two incidences to the path count."
RESULT = "Both counters find the same two endpoints in every nontrivial path."
END = "The argument applies to finite paths whose edges can be traversed in order."


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_single_and_split_project_match_in_both_modes(tmp_path, monkeypatch):
    root = tmp_path / "paper with spaces"
    intro = r"\section*[Short]{\textbf{Introduction}}" + "\n" + INTRO
    method = r"\section{Methods}" + "\n" + METHOD
    results = r"\section{Results}\subsection{Counts}" + "\n" + RESULT
    discussion = r"\section{Discussion}" + "\n" + END
    body = f"{intro}\n{method}\n{results}\n{discussion}"
    template = "\\documentclass{article}\n\\author{Anonymous Authors}\n\\begin{document}\n%s\n\\end{document}"
    single = write(root / "single.tex", template % body)
    project = write(
        root / "main.tex",
        template
        % r"""\input{chapters/intro}
\include{chapters/methods.tex}
\input{sections/results and discussion}""",
    )
    write(root / "chapters/intro.tex", intro)
    write(root / "chapters/methods.tex", method)
    write(
        root / "sections/results and discussion.tex",
        r"""\input results.tex
\input{../discussion}""",
    )
    write(root / "sections/results.tex", results)
    write(root / "discussion.tex", discussion)
    monkeypatch.chdir(tmp_path)
    for mode in ("intro", "full"):
        baseline = load_input(single, mode, tmp_path, True)
        split = load_input(str(project.relative_to(tmp_path)), mode, tmp_path, True)
        left = prepare(baseline, mode, "strict")
        right = prepare(split, mode, "strict")
        assert left.intro == right.intro == {"I0001": INTRO}
        assert left.ident == right.ident
        assert (
            left.intro_check["anonymity"]
            == right.intro_check["anonymity"]
            == "screened"
        )
        assert left.body == right.body
        if mode == "full":
            assert list(right.body.values()) == [METHOD, RESULT, END]
            assert right.sections["B0002"] == "Results / Counts"
            assert (
                right.body_check["completeness"]
                == right.body_check["anonymity"]
                == "screened"
            )
            quote = Evidence().locate(right.body, "B0002", "the same two endpoints")
            assert RESULT[quote["start"] : quote["end"]] == quote["quote"]
            with pytest.raises(EvidenceError):
                Evidence().locate(right.body, "B0002", "exactly two endpoints")
        else:
            assert not right.body
    monkeypatch.setenv("PUBLICATION_REVIEW_CACHE", str(tmp_path / "cache"))
    with patch(
        "publication_review.reader.sync_request", side_effect=RuntimeError("模型不可用")
    ):
        assert main([str(project), "--intro-only", "-o", "intro-review"]) == 1
    r = json.loads(Path("intro-review/report.json").read_bytes())
    assert r["mode"] == "intro" and r["body"]["status"] == "not_requested"


def test_identity_sections_comments_citations_and_unexecuted_code(tmp_path):
    src = r"""\documentclass{article}
\author{Ada Example\thanks{A named author's note.} \and Robin Writer}
\affiliation{Example Institute}
\newcommand{\oldchapter}{\input{not-present}}
\begin{document}
\section{Introduction}
Ada Example and Robin Writer count finite paths with independent instruments.
The first counter matches 95\% of the paths. % a private draft note
\section{Methods}
Our code is available at \href{https://example.org/private-project}{this repository}.
\def\unused#1{\input{also-not-present}}
\iffalse \input{draft} \else Active material remains visible here. \fi
\begin{verbatim}
\input{example-only}
\section{Pretend}
\end{verbatim}
\section{Results}
The ratio $a_{i+j}=\frac{b_i}{c_j}$ agrees with the observed counts.\citep{ExamplePrivateKey}
\includegraphics{private-figure-name}
\section{Discussion}
The counts only apply to the finite paths in our sample.
\begin{acks}We thank Private Helper.\end{acks}
\begin{thebibliography}{9}\bibitem{x} Private Bibliography.\end{thebibliography}
\appendix\section{Additional cases}An additional case has two vertices.
\end{document}
\input{ignored-tail}
"""
    paper = load_input(write(tmp_path / "main.tex", src), "full", tmp_path, True)
    author = prepare(paper, "full")
    strict = prepare(paper, "full", "strict")
    payload = "\n".join(
        [*author.intro.values(), *author.body.values(), *author.sections.values()]
    )
    for private in (
        "Ada Example",
        "Robin Writer",
        "Example Institute",
        "Private Helper",
        "Private Bibliography",
        "ExamplePrivateKey",
        "private-project",
        "private-figure-name",
        "private draft note",
        "example-only",
        "Pretend",
        "not-present",
        "ignored-tail",
    ):
        assert private not in payload
    assert "95%" in payload and r"$a_{i+j}=\frac{b_i}{c_j}$" in payload
    assert "Active material" in payload and "An additional case" in payload
    assert (
        strict.intro_check["anonymity"] == strict.body_check["anonymity"] == "blocked"
    )
    assert (
        author.intro_check["anonymity"]
        == author.body_check["completeness"]
        == "screened"
    )


def test_body_only_identity_leaves_anonymous_introduction_usable(tmp_path):
    tex = r"""\author{Anonymous Authors}\begin{document}\section{Introduction}
We compare two independent counters in several finite graphs.
\section{Results}Both counters find the same two endpoints in every nontrivial path.
\section{Discussion}The claim only applies to simple paths.
\begin{acks}We thank the team for its support.\end{acks}\end{document}"""
    paper = load_input(write(tmp_path / "main.tex", tex), "full", tmp_path, True)
    strict = prepare(paper, "full", "strict")
    assert strict.intro_check["anonymity"] == "screened"
    assert strict.body_check["anonymity"] == "blocked"


def test_theorem_environments_and_math_source(tmp_path):
    tex = (
        r"""\documentclass{article}
\newtheorem{pathlemma}{Lemma}
\begin{document}\section{引言}"""
        + INTRO
        + r"""
\section{Preliminaries}"""
        + METHOD
        + r"""
\section{Ladders}
\begin{pathlemma}Every nontrivial finite path has exactly two terminal vertices.\end{pathlemma}
\begin{proof}Following the path from either end visits the two terminal vertices once and each interior vertex twice.
The identity $\{a_{i+j}\}$ uses the endpoint labels.\end{proof}
\bibliography{my-private-bib}
\end{document}"""
    )
    paper = load_input(write(tmp_path / "main.tex", tex), "full", tmp_path, True)
    s = prepare(paper, "full")
    assert s.body_check["completeness"] == "screened"
    assert r"$\{a_{i+j}\}$" in " ".join(s.body.values())
    assert "my-private-bib" not in str(s.body)
    with pytest.raises(ValueError, match="LaTeX"):
        load_input(
            write(tmp_path / "cut.tex", tex.replace(r"\end{proof}", "")),
            "full",
            tmp_path,
            True,
        )


@pytest.mark.parametrize(
    ("include", "message"),
    [
        ("missing", "找不到"),
        ("main", "循环"),
        ("../outside", "超出"),
        ("/outside", "相对路径"),
        ("private.json", ".tex"),
        (r"\chosen", "静态"),
        ("link", "超出"),
    ],
)
def test_project_boundary_and_missing_files(tmp_path, include, message):
    project = tmp_path / "project"
    outside = write(tmp_path / "outside.tex", "Private text.")
    entry = write(
        project / "main.tex",
        r"\section{Introduction}" + INTRO + "\n" + r"\input{" + include + "}",
    )
    (project / "link.tex").symlink_to(outside)
    with pytest.raises(ValueError, match=message):
        load_input(entry, "full", tmp_path, True)


def test_missing_introduction_encoding_and_expansion_budget(tmp_path):
    p = write(tmp_path / "main.tex", r"\section{Results}" + RESULT)
    with pytest.raises(ValueError, match="Introduction"):
        load_input(p, "intro", tmp_path, True)
    p.write_bytes(b"\xff\xfe\x01")
    with pytest.raises(ValueError, match="UTF-8"):
        load_input(p, "intro", tmp_path, True)
    write(p, r"\input{part}\input{part}")
    part = write(tmp_path / "part.tex", r"\section{Introduction}" + INTRO)
    with pytest.raises(ValueError, match="大小上限"):
        latex_paper(p, "intro", p.stat().st_size + part.stat().st_size)


def test_remote_tex_cannot_resolve_files_from_local_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write(tmp_path / "local.tex", r"\section{Introduction}" + INTRO)
    monkeypatch.setattr(
        "publication_review.inputs.fetch", lambda _: (rb"\input{local}", "text/plain")
    )
    with pytest.raises(ValueError, match="本地"):
        load_input("https://example.org/main.tex", "full", tmp_path, False)


def test_active_version_and_private_environment_boundaries(tmp_path):
    src = r"""\newif\ifdraft\draftfalse
\section{Introduction}We count endpoints by traversing the path in both directions.
\begin{acks}We thank Private Person.\end{acks}
Both directions reach the same final pair.
\section{Results}\ifdraft\input{absent-draft}\else Both counters agree.\fi
\begin{acks}We thank Private Person again.\end{acks}
The path length does not affect the result.
\section{Discussion}The claim applies to finite simple paths."""
    paper = load_input(write(tmp_path / "main.tex", src), "full", tmp_path, True)
    author = prepare(paper, "full")
    assert "Both directions" in " ".join(author.intro.values())
    assert "The path length" in " ".join(author.body.values())
    assert "Private Person" not in str([author.intro, author.body])
    assert prepare(paper, "full", "strict").intro_check["anonymity"] == "blocked"


@pytest.mark.parametrize(
    ("opening", "closing"),
    [
        ("{", "}"),
        (r"\begin{quotation}", r"\end{quotation}"),
        (r"\textbf{", "}"),
        ("$", "$"),
        (r"\begingroup", r"\endgroup"),
    ],
)
def test_local_switch_selects_the_final_claim_after_group(tmp_path, opening, closing):
    tex = (
        r"\newif\ifdraft\draftfalse\section{Introduction}"
        + opening
        + r"\input{turn-on}\ifdraft Local claim.\else Wrong local claim.\fi"
        + r"{\draftfalse\ifdraft Wrong nested claim.\else Nested claim.\fi}"
        + r"\ifdraft Restored local claim.\else Wrong restored claim.\fi"
        + closing
        + r"\ifdraft Draft claim.\else Final claim.\fi"
    )
    write(tmp_path / "turn-on.tex", r"\drafttrue")
    paper = load_input(write(tmp_path / "main.tex", tex), "intro", tmp_path, True)
    intro = paper["introduction"]
    assert all(
        s in intro
        for s in (
            "Local claim.",
            "Nested claim.",
            "Restored local claim.",
            "Final claim.",
        )
    )
    assert "Draft claim." not in intro and "Wrong" not in intro


def test_preamble_group_restores_switch_but_explicit_global_survives(tmp_path):
    tex = r"""\documentclass{article}
\newif\ifdraft\draftfalse{\drafttrue}
\begin{document}\section{Introduction}
\ifdraft Wrong version.\else Initially final.\fi
\begin{quote}\draftfalse{\global% an intervening comment
\drafttrue}\end{quote}
\ifdraft Globally changed.\else Wrong version.\fi
\end{document}"""
    paper = load_input(write(tmp_path / "main.tex", tex), "intro", tmp_path, True)
    intro = paper["introduction"]
    assert "Initially final." in intro and "Globally changed." in intro
    assert "Wrong version." not in intro


def test_input_can_open_a_group_that_ends_in_the_main_file(tmp_path):
    tex = r"""\newif\ifdraft\section{Introduction}
\input{part}\ifdraft Inside group.\else Wrong version.\fi\egroup
\ifdraft Wrong version.\else After group.\fi"""
    write(tmp_path / "part.tex", r"\bgroup\drafttrue")
    path = write(tmp_path / "main.tex", tex)
    intro = load_input(path, "intro", tmp_path, True)["introduction"]
    assert (
        "Inside group." in intro
        and "After group." in intro
        and "Wrong version." not in intro
    )
    write(path, tex.replace(r"\egroup", ""))
    with pytest.raises(ValueError, match="分组边界"):
        load_input(path, "intro", tmp_path, True)


def test_layout_alternatives_keep_captions_and_surrounding_text(tmp_path):
    tex = r"""\section{Introduction}We count both endpoints of each finite path independently.
\section{Results}Both counters agree on all paths.
\ifprint
\begin{table}[ht]
\else \begin{table}[b]
\fi
\caption{Paths in the sample.}\end{table}
\begin{figure}
\ifprint
\begin{tikzpicture}[scale=.85]\scriptsize
\else \begin{tikzpicture}\footnotesize
\fi
Drawing commands stay out of the manuscript.
\end{tikzpicture}
\input{diagram.pdf_tex}\caption{Endpoints in the smallest path.}\end{figure}
\section{Discussion}The argument applies to finite paths."""
    path = write(tmp_path / "main.tex", tex)
    paper = prepare(load_input(path, "full", tmp_path, True), "full")
    body = " ".join(paper.body.values())
    assert "Paths in the sample." in body and "Endpoints in the smallest path." in body
    assert "Drawing commands" not in body and "diagram" not in body
    write(path, tex + r"\input{ordinary-section.pdf_tex}")
    with pytest.raises(ValueError, match="只支持包含 .tex"):
        load_input(path, "full", tmp_path, True)


def test_grouped_preamble_identity_and_unresolved_version(tmp_path):
    doc = r"\begin{document}\section{Introduction}" + INTRO + r"\end{document}"
    path = write(tmp_path / "main.tex", r"{\author{Ada Example}}" + doc)
    paper = prepare(load_input(path, "intro", tmp_path, True), "intro", "strict")
    assert paper.intro_check["anonymity"] == "blocked"
    for preamble in (
        r"\ifreviewversion{\author{Ada Example}}\fi",
        r"\newif\ifdraft\ifreviewversion\drafttrue\fi",
    ):
        write(path, preamble + doc)
        with pytest.raises(ValueError, match="条件分支"):
            load_input(path, "intro", tmp_path, True)


@pytest.mark.parametrize(
    "extra",
    [
        r"\newcommand{\hiddenmethod}{\section{Methods}}\hiddenmethod",
        r"\ifreviewversion Draft text.\else Final text.\fi",
        r"\includeonly{main}",
        r"{\newif\iflocal\localtrue}\iflocal Hidden material.\fi",
    ],
)
def test_ambiguous_structure_has_an_actionable_error(tmp_path, extra):
    p = write(tmp_path / "main.tex", r"\section{Introduction}" + INTRO + "\n" + extra)
    with pytest.raises(ValueError, match="PDF"):
        load_input(p, "full", tmp_path, True)


def test_short_and_accented_names_are_removed_from_author_view(tmp_path):
    tex = r"""\author{张三 \and Ren\'{e} Dubois}
\section{Introduction}张三 and Ren\'{e} Dubois independently counted all endpoints of the paths.
\section{Results}The two counts agree for every input."""
    source = prepare(
        load_input(write(tmp_path / "main.tex", tex), "intro", tmp_path, True), "intro"
    )
    text = " ".join(source.intro.values())
    assert "张三" not in text and "Dubois" not in text and text.count("[redacted]") == 2


def test_symbolic_link_loop_is_reported_as_an_input_error(tmp_path):
    write(tmp_path / "main.tex", r"\section{Introduction}" + INTRO + r"\input{loop}")
    (tmp_path / "loop.tex").symlink_to("loop.tex")
    assert main([str(tmp_path / "main.tex"), "--out", str(tmp_path / "out")]) == 2
