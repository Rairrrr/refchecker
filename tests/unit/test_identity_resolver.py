"""
Unit + regression tests for the identity resolver layer.

The headline regression case is "GAN false positive": Semantic Scholar
returns a poisoned candidate (paper c68796f833…) whose title field was
misrecorded as "GENERATIVE ADVERSARIAL NETS" but whose actual authors and
year belong to a different Yoon 2018 paper. The old find_best_match took
this as a match by title alone, causing the real Goodfellow GAN paper to
be reported as ❌/🚩.

These tests pin the new behavior: such candidates must be REJECTED, not
ACCEPTED, so the caller can fall back to the next candidate (and find the
real GAN at top-5 in the same search results).
"""

import pytest

from refchecker.core.identity_resolver import (
    Decision,
    is_acceptable_candidate,
)


# ─────────────────────────────────────────────────────────────
# The GAN regression case — concrete fixtures derived from the
# actual Semantic Scholar response observed on 2026-05-25.
# ─────────────────────────────────────────────────────────────


CITED_GAN = {
    'title': 'Generative Adversarial Nets',
    'year': 2014,
    'authors': [
        'Goodfellow, Ian', 'Pouget-Abadie, Jean', 'Mirza, Mehdi',
        'Xu, Bing', 'Warde-Farley, David', 'Ozair, Sherjil',
        'Courville, Aaron', 'Bengio, Yoshua',
    ],
    'venue': 'Advances in Neural Information Processing Systems',
}


# This is the poisoned S2 entry that currently breaks refchecker.
POISONED_S2_CANDIDATE = {
    'paperId': 'c68796f833a7151f0a63d1d1608dc902b4fdc9b6',
    'title': 'GENERATIVE ADVERSARIAL NETS',
    'authors': [
        {'name': 'Individualized Treat'},
        {'name': 'Jinsung Yoon'},
    ],
    'year': 2018,
    'externalIds': {'CorpusId': 10319744},
}


# This is the real Goodfellow GAN paper, observed at rank 5 in S2 search.
REAL_GAN_CANDIDATE = {
    'paperId': '86ee1835a5670e23dc5deef9a3f9c01ecb9c5f10',
    'title': 'Generative Adversarial Nets',
    'authors': [
        {'name': 'I. Goodfellow'},
        {'name': 'Jean Pouget-Abadie'},
        {'name': 'Mehdi Mirza'},
        {'name': 'Bing Xu'},
        {'name': 'David Warde-Farley'},
        {'name': 'Sherjil Ozair'},
        {'name': 'Aaron C. Courville'},
        {'name': 'Yoshua Bengio'},
    ],
    'year': 2014,
    'venue': 'NIPS',
}


# ───────────── Headline regression tests ─────────────


def test_poisoned_gan_candidate_is_rejected():
    """The poisoned S2 entry must be rejected — author overlap is zero."""
    decision = is_acceptable_candidate(
        CITED_GAN, POISONED_S2_CANDIDATE, base_score=1.0
    )
    assert decision.accepted is False, (
        f"poisoned candidate should be rejected; got Decision={decision}"
    )
    # The reason must clearly mention authors so debugging is easy.
    reason_text = ' | '.join(decision.reasons).lower()
    assert 'author' in reason_text, (
        f"reject reason should mention author mismatch; got reasons={decision.reasons}"
    )


def test_real_gan_candidate_is_accepted():
    """The real Goodfellow GAN paper must be accepted."""
    decision = is_acceptable_candidate(
        CITED_GAN, REAL_GAN_CANDIDATE, base_score=1.0
    )
    assert decision.accepted is True, (
        f"real GAN paper should be accepted; got Decision={decision}"
    )


def test_find_best_match_prefers_real_over_poisoned():
    """End-to-end: find_best_match given [poisoned, real] must return real."""
    from refchecker.utils.text_utils import find_best_match
    match, score = find_best_match(
        [POISONED_S2_CANDIDATE, REAL_GAN_CANDIDATE],
        cleaned_title='Generative Adversarial Nets',
        year=2014,
        authors=CITED_GAN['authors'],
    )
    assert match is not None, (
        "find_best_match returned None — should fall through to real GAN"
    )
    assert match['paperId'] == REAL_GAN_CANDIDATE['paperId'], (
        f"expected real GAN paper, got paperId={match.get('paperId')!r} "
        f"title={match.get('title')!r}"
    )


def test_find_best_match_returns_none_when_only_poisoned():
    """If the ONLY candidate is poisoned, find_best_match returns None so
    the caller will fall back to the next checker — NOT silently accept."""
    from refchecker.utils.text_utils import find_best_match
    match, score = find_best_match(
        [POISONED_S2_CANDIDATE],
        cleaned_title='Generative Adversarial Nets',
        year=2014,
        authors=CITED_GAN['authors'],
    )
    assert match is None, (
        f"only candidate is poisoned; find_best_match must return None "
        f"so caller falls back, got match={match}"
    )


# ───────────── Strong-ID short-circuit tests ─────────────


def test_doi_exact_match_short_circuits():
    """Identical DOI is a definitive accept even if title differs."""
    cited = {'title': 'Title A', 'doi': '10.1234/abcd'}
    candidate = {
        'title': 'Title B (alternate)',
        'externalIds': {'DOI': '10.1234/abcd'},
    }
    decision = is_acceptable_candidate(cited, candidate)
    assert decision.accepted is True
    assert any('doi' in r.lower() for r in decision.reasons)


def test_arxiv_exact_match_short_circuits():
    """Identical arXiv ID is a definitive accept."""
    cited = {'title': 'Original Preprint Title', 'arxiv_id': '1706.03762'}
    candidate = {
        'title': 'Renamed Conference Version',
        'externalIds': {'ArXiv': '1706.03762'},
    }
    decision = is_acceptable_candidate(cited, candidate)
    assert decision.accepted is True
    assert any('arxiv' in r.lower() for r in decision.reasons)


# ───────────── Rule-specific tests ─────────────


def test_rule1_low_title_similarity_rejected():
    """Rule 1: title similarity below floor."""
    cited = {'title': 'Quantum Cryptography in Distributed Systems'}
    candidate = {'title': 'A Survey of Cat Behavior'}
    decision = is_acceptable_candidate(cited, candidate, base_score=0.1)
    assert decision.accepted is False
    assert any('title similarity' in r.lower() for r in decision.reasons)


def test_rule3_containment_rejected_without_author_anchor():
    """Rule 3: cited title is substring of much longer candidate title,
    no first-author match, no strong-ID match → reject."""
    cited = {
        'title': 'Generative Adversarial Nets',
        'authors': ['SomeoneElse, A'],  # different from candidate
    }
    candidate = {
        'title': 'GANITE: Estimation of Individualized Treatment Effects '
                 'using Generative Adversarial Nets',
        'authors': [{'name': 'Jinsung Yoon'}, {'name': 'James Jordon'}],
    }
    decision = is_acceptable_candidate(cited, candidate, base_score=1.0)
    assert decision.accepted is False
    # Could be rejected by Rule 2 OR Rule 3 — both correct.


def test_rule4_short_title_with_no_evidence_rejected():
    """Rule 4: 'Adam' alone with no matching evidence → reject."""
    cited = {
        'title': 'Adam',
        'year': 2015,
        'authors': ['Kingma, Diederik'],
        'venue': 'ICLR',
    }
    # Same title, but no matching author/year/venue
    candidate = {
        'title': 'Adam',
        'year': 1999,
        'authors': [{'name': 'Different Author'}],
        'venue': 'Some Other Venue',
    }
    decision = is_acceptable_candidate(cited, candidate, base_score=1.0)
    assert decision.accepted is False


def test_rule4_short_title_with_year_evidence_accepted():
    """Rule 4 escape: short title + matching year → accept."""
    cited = {
        'title': 'Adam',
        'year': 2015,
        'authors': ['Kingma, Diederik'],
    }
    candidate = {
        'title': 'Adam',
        'year': 2015,
        'authors': [{'name': 'Diederik P. Kingma'}],
    }
    decision = is_acceptable_candidate(cited, candidate, base_score=1.0)
    assert decision.accepted is True


# ───────────── Decision API tests ─────────────


def test_decision_always_has_reasons():
    """Decision must always carry at least one reason for debuggability."""
    decision = is_acceptable_candidate(
        {'title': 'X'}, {'title': 'X'}, base_score=0.5
    )
    assert len(decision.reasons) >= 1


def test_decision_is_immutable():
    """Decision is a frozen dataclass — must not allow mutation."""
    decision = Decision(accepted=True, score=1.0, reasons=['ok'])
    with pytest.raises((AttributeError, Exception)):
        decision.accepted = False  # type: ignore
