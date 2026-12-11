from math import isclose

import numpy as np
import pytest

from . import data
from .engineering import bill_summary, projected_cost, usage
from .human import exact_note, rating, source_precedes_rating
from .retrieval import exclude, fixture
from .statistics import auc, bootstrap, combine, half_pairs, human_pairs, proportion, rank_correlation


def test_seal_and_directory_aliases(tmp_path, monkeypatch):
    seal = tmp_path/"sealed"
    seal.mkdir()
    alias = tmp_path/"alias"
    alias.symlink_to(seal, target_is_directory=True)
    monkeypatch.setattr(data,"ROOT",tmp_path)
    monkeypatch.setattr(data,"FORBIDDEN",(seal,))
    for forbidden in (seal/"made-up", alias/"made-up"):
        with pytest.raises(ValueError):
            data.guarded(forbidden)
    assert data.guarded(tmp_path/"safe") == tmp_path/"safe"
    with pytest.raises(ValueError):
        data.bound_file(tmp_path,"../elsewhere","unused")


def test_individual_rating_is_overall_not_confidence():
    assert rating({"recommendation":{"value":"6: marginal accept"},"confidence":5}) == 6
    assert rating({"overall":"10.0", "rating":10}) == 10
    for bad in ({"overall":0},{"overall":6,"rating":3},{"rating":"5/10"},{"confidence":4}):
        assert rating(bad) is None


def test_transcript_witness_precedes_original_review_creation():
    paper = {"carrier":"transcript","source":{"last_blind_modification":"1970-01-01T00:00:10+00:00"}}
    assert source_precedes_rating(paper, 10_001)
    for earlier in (None, 9_999, 10_000):
        assert not source_precedes_rating(paper, earlier)
    assert source_precedes_rating({"carrier":"initial_md_tex"}, None)


def test_join_demands_same_forum_revision_digest_and_early_author_boundary():
    from datetime import datetime, timezone
    t = int(datetime(2022,11,1,tzinfo=timezone.utc).timestamp()*1000)
    n = dict(id="q",forum="p",replyto="p",tmdate=t,invitation="ICLR.cc/2023/Conference/Paper4/-/Official_Review",
             signatures=["ICLR.cc/2023/Conference/Paper4/Reviewer_ab"],
             content={"strength_and_weaknesses":"full archived note","rating":"7: good"})
    ref = dict(id="q",forum="p",modified_ms=t,text_sha256=data.sha(b"full archived note"),first_author_reply_ms=t+1)
    assert exact_note(n,ref,"ICLR-2023")[1] == 7
    for change in ({"first_author_reply_ms":t},{"text_sha256":"wrong"},{"modified_ms":t+3},{"forum":"other"}):
        assert exact_note(n,ref|change,"ICLR-2023") is None
    assert exact_note(n|{"signatures":["Author"]},ref,"ICLR-2023") is None


def test_midrank_and_auc_ties():
    paper = [[(1,1)],[(1,2)],[(3,3)]]
    weights = np.ones((1,3))
    r = rank_correlation(paper,weights)[0]
    assert isclose(r,np.corrcoef([1.5,1.5,3],[1,2,3])[0,1])
    assert np.isnan(rank_correlation([[(4,1)],[(4,2)],[(4,3)]],weights)[0])
    score, pairs = auc([2,2,1],[True,False,False],weights)
    assert pairs == 2 and score[0] == .75
    assert auc([2,2,1],[True]*3,weights)[1] == 0


def test_equal_paper_mass_orientation_and_all_balanced_partitions():
    assert len(human_pairs([2,3,5])) == 6
    assert sorted(half_pairs([1,2,3])) == sorted([(1,2.5),(2.5,1),(2,2),(2,2),(3,1.5),(1.5,3)])
    assert len(half_pairs([1,2,3,4])) == 6
    samples = [human_pairs(g) for g in ([2,3],[4,5,4],[1,4,1,4])]
    w = np.ones((1,len(samples)))
    doubled = [list(reversed(p))*2 if i==2 else p for i,p in enumerate(samples)]
    flipped = [[(b,a) for a,b in p] for p in samples]
    for variants in (doubled,flipped):
        assert np.allclose(rank_correlation(samples,w),rank_correlation(variants,w))


def test_bootstrap_preserves_tier_and_paper_changes_midrank():
    tiers = ["Poster","Poster","Reject"]
    weights = bootstrap(tiers,seed=7,reps=100)
    assert np.all(weights[:,:2].sum(1) == 2)
    assert np.all(weights[:,2] == 1)
    assert np.array_equal(weights,bootstrap(tiers,seed=7,reps=100))
    rows = [[(2,1)],[(3,3)],[(6,2)]]
    r = rank_correlation(rows,np.array([[2,1,1]]))[0]
    manual = np.corrcoef([1.5,1.5,3,4],[1.5,1.5,4,3])[0,1]
    assert isclose(r,manual)


def test_no_cross_edition_auc_pairs():
    merged = combine([(np.array([.75]),2),(np.array([.5]),8),(np.array([np.nan]),0)])
    assert merged[0] == .55
    assert proportion(0,0)["fraction"] is None


def test_cost_cache_write_long_boundary_and_full_reruns():
    x = {"input_tokens":100000,"cached_input_tokens":10000,"cache_write_tokens":20000,"output_tokens":2000}
    assert isclose(projected_cost("Batch",x),(.07+.0005+.025+.01))
    assert projected_cost("Sync",x) == 2*projected_cost("Batch",x)
    assert isclose(projected_cost("Batch",usage(272000,0)),.272)
    assert isclose(projected_cost("Batch",usage(272001,0)),.544002)
    result = bill_summary([[x,usage(800,1200)]])
    for k in (2,3):
        assert isclose(result["Sync"][str(k)]["mean"],k*result["Sync"]["1"]["mean"])


def test_retrieval_fail_closed():
    cases = fixture()
    assert cases["prior"] == "eligible"
    assert all(x != "eligible" for k,x in cases.items() if k!="prior")
    assert cases["cites_preprint"] == "cites_target"
    assert cases["ambiguous_title"] == "ambiguous_work_identity"
    assert cases["renamed"] == cases["variant_title"] == "same_work_or_near_duplicate"
    with pytest.raises(ValueError):
        exclude({}, [], "2020-01-01")


def test_real_local_tex_and_url_marker(tmp_path):
    from publication_review.inputs import load_input
    from publication_review.source import prepare
    p = tmp_path/"paper.tex"
    p.write_text(r"""\documentclass{article}
\begin{document}
\section{Introduction}
This development fixture compares two measurements and states a testable prediction.
\section{Method}
We compare the two measurements under the same conditions in all settings.
\section{Results}
The estimates match all measured parameters. A public baseline is at https://example.org/data.
\section{Conclusion}
The evidence supports the prediction within the investigated parameter range.
\end{document}""")
    s = prepare(load_input(p,"full",None,offline=True),"full")
    assert "[URL]" in " ".join(s.body.values())
    assert s.body_check["completeness"] != "blocked"
