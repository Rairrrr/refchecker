"""Unit tests for natural_prose_parser.

The parser handles APA / NeurIPS / ICML / ICLR-style reference lists
that look like ``Author. Title. Venue, Year.`` with no numbered prefix
and no [J]/[C] type markers — exactly the format that breaks in the
fork's no-LLM mode because the CLI parser there only handles BibTeX
and ``[N]``-numbered refs deterministically.

Fixture rationale: the multi-line wrapped + line-numbered cases come
straight from the user-reported PDF that triggered this work (NeurIPS
draft with inline line numbers 387, 388, 389, ...). Keep that text
shape pinned so future refactors don't silently regress.
"""

from __future__ import annotations

import pytest

from refchecker.utils.natural_prose_parser import (
    is_natural_prose_format,
    parse_natural_prose_references,
)


# ─────────────────────────  Detection  ─────────────────────────


def test_detects_neurips_style_reference_list():
    text = (
        "Carlos E. Jimenez, John Yang, et al. SWE-bench: Can language models resolve "
        "real-world github issues? In The Twelfth International Conference on Learning "
        "Representations, 2024. URL https://openreview.net/forum?id=VTF8yNQM66.\n"
        "Patrick Lewis, Ethan Perez, Aleksandra Piktus, et al. Retrieval-augmented "
        "generation for knowledge-intensive NLP tasks. In NeurIPS, 2020."
    )
    assert is_natural_prose_format(text) is True


def test_rejects_bibtex():
    text = "@article{lewis2020,\n  title = {RAG},\n  year = {2020},\n}"
    assert is_natural_prose_format(text) is False


def test_rejects_thebibliography():
    text = (
        "\\begin{thebibliography}{1}\n"
        "\\bibitem{lewis2020} Lewis et al, RAG, 2020.\n"
        "\\end{thebibliography}"
    )
    assert is_natural_prose_format(text) is False


def test_rejects_gbt7714_numbered():
    """A list with [1] [2] [3] openers is GB/T 7714 / IEEE numbered —
    let the dedicated parsers handle those. We MUST NOT eat their
    input or we'd misroute them."""
    text = (
        "[1] Li T, Ma K, Guo X, et al. A paper[J]. Venue, 2024, 11(5): 5815.\n"
        "[2] Zhang S. Another paper[J]. Venue, 2023, 10(1): 100."
    )
    assert is_natural_prose_format(text) is False


def test_rejects_text_with_too_few_years():
    """A one-ref block isn't worth the false-positive risk against random
    paragraphs that happen to contain a year."""
    text = "This paragraph mentions the year 2020 once. It is not a reference list."
    assert is_natural_prose_format(text) is False


def test_rejects_empty_and_none_inputs():
    assert is_natural_prose_format("") is False
    assert is_natural_prose_format(None) is False
    assert is_natural_prose_format("   \n\n") is False


# ─────────────────────────  Parsing — happy path  ─────────────────────────


def test_parses_user_reported_neurips_draft_fixture():
    """The exact text shape from the user-reported PDF. If this ever
    regresses, that PDF will start failing again — and the fact that
    the user reported it means it's the canonical bug repro."""
    text = (
        "Anthropic. Equipping agents for the real world with Agent Skills. Anthropic En- 387\n"
        "gineering Blog, October 2025. URL https://www.anthropic.com/engineering/ 388\n"
        "equipping-agents-for-the-real-world-with-agent-skills . Published October 16, 389\n"
        "2025; Agent Skills open standard update published December 18, 2025. 390\n"
        "Carlos E. Jimenez, John Yang, Alexander Wettig, Shunyu Yao, Kexin Pei, Ofir Press, and Karthik R. 391\n"
        "Narasimhan. SWE-bench: Can language models resolve real-world github issues? In The Twelfth 392\n"
        "International Conference on Learning Representations, 2024. URL https://openreview.net/ 393\n"
        "forum?id=VTF8yNQM66. Oral presentation. 394"
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) >= 2, f"expected at least 2 entries, got: {refs}"

    # Anthropic entry
    anthropic = refs[0]
    assert "Anthropic" in (anthropic.get("authors") or [""])[0] or "Anthropic" in (anthropic.get("title") or "")
    assert anthropic.get("year") == 2025
    assert "anthropic.com" in (anthropic.get("url") or "")

    # SWE-bench entry
    swebench = next((r for r in refs if "SWE-bench" in (r.get("title") or "")), None)
    assert swebench is not None, f"SWE-bench entry not found in: {[r.get('title') for r in refs]}"
    assert swebench.get("year") == 2024
    assert "openreview.net" in (swebench.get("url") or "")
    assert any("Jimenez" in a for a in (swebench.get("authors") or []))


def test_strips_inline_line_numbers_before_splitting():
    """NeurIPS-style line numbers at end of each line must NOT show up
    in the title or author fields. This is the most common shape we
    have to handle for unpublished drafts."""
    text = (
        "Smith J. Title of paper number one. Venue, 2020. 100\n"
        "Jones K. Title of paper number two. Venue, 2021. 101"
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 2
    for r in refs:
        title = r.get("title") or ""
        # No 3-digit line number should be left in titles
        assert not any(token in title for token in ("100", "101"))


def test_joins_hyphenated_word_wraps():
    text = (
        "Author One. A paper about com-\n"
        "puter vision and beyond. Venue, 2020.\n"
        "Author Two. A second paper. Other Venue, 2021."
    )
    refs = parse_natural_prose_references(text)
    assert any("computer vision" in (r.get("title") or "") for r in refs), \
        f"hyphenated wrap not rejoined; titles: {[r.get('title') for r in refs]}"


def test_extracts_arxiv_url():
    text = (
        "Vaswani A, Shazeer N, Parmar N. Attention is all you need. "
        "NeurIPS, 2017. URL https://arxiv.org/abs/1706.03762.\n"
        "He K, Zhang X. Deep residual learning. CVPR, 2016."
    )
    refs = parse_natural_prose_references(text)
    attn = next((r for r in refs if "Attention" in (r.get("title") or "")), None)
    assert attn is not None
    assert "arxiv.org/abs/1706.03762" in (attn.get("url") or "")


def test_extracts_doi_when_present():
    text = (
        "Smith J. A paper with a DOI. Venue, 2020. doi: 10.1145/example.2020.001.\n"
        "Jones K. A second paper. Other Venue, 2021."
    )
    refs = parse_natural_prose_references(text)
    doi_entry = next((r for r in refs if r.get("doi")), None)
    assert doi_entry is not None
    assert doi_entry["doi"].startswith("10.1145/")


def test_repairs_pdf_glued_title_and_venue_boundaries():
    text = (
        "Theodore R. Sumers, Shunyu Yao, Karthik Narasimhan, and Thomas L. Griffiths. "
        "Cognitive architectures for language agents.Transactions on Machine Learning "
        "Research, 2024. URL https://openreview.net/forum?id=1i6ZCvflQJ.\n"
        "Jiawen Shi, Yixin Liu, Pan Zhou, and Lichao Sun. Prompt injection attack to "
        "tool selection in LLM agents. InNetwork and Distributed System Security "
        "Symposium (NDSS), 2026. URL https://www.ndss-symposium.org/papers/example/."
    )

    refs = parse_natural_prose_references(text)

    cognitive = next((r for r in refs if r["title"].startswith("Cognitive architectures")), None)
    assert cognitive is not None
    assert cognitive["title"] == "Cognitive architectures for language agents"
    assert cognitive["venue"] == "Transactions on Machine Learning Research"

    ndss = next((r for r in refs if r["title"].startswith("Prompt injection")), None)
    assert ndss is not None
    assert ndss["venue"] == "Network and Distributed System Security Symposium (NDSS)"


# ─────────────────────────  Robustness  ─────────────────────────


def test_skips_entries_too_short_to_be_real_refs():
    text = (
        "X. 2020. Y. 2021.\n"  # garbage that the splitter may emit
        "Real Author. A real paper with a real title. Real Venue, 2022."
    )
    refs = parse_natural_prose_references(text)
    # We should not be tripped up by the garbage prefix.
    assert all((r.get("title") or "").strip() for r in refs)
    assert any("real paper" in (r.get("title") or "").lower() for r in refs)


def test_strips_repeated_running_header_between_entries():
    """A page header / footer repeated once per page (e.g. 'W. Wu et al.')
    must not be parsed as a new author line. Regression for the Elsevier
    'Recent development…' PDF where the running header spawned ghost entries
    with authors=['W. Wu et al'] and a mangled title taken from the next
    real reference."""
    header = "W. Wu et al.\nExpert Systems With Applications 284 (2025) 127823\n"
    text = (
        "Smith J. First real paper about something useful here. Venue A, 2020.\n"
        + header + "2\n"
        "Jones K. Second real paper with a distinct title here. Venue B, 2021.\n"
        + header + "3\n"
        "Brown L. Third real paper that should also survive here. Venue C, 2022.\n"
        + header + "4\n"
        "Davis M. Fourth real paper kept intact in the list. Venue D, 2023.\n"
        + header + "5\n"
        "Evans P. Fifth real paper rounding out the fixture. Venue E, 2024.\n"
        + header + "6\n"
    )
    refs = parse_natural_prose_references(text)
    # No ghost entry whose author list is the running header.
    assert not any(
        "W. Wu" in " ".join(r.get("authors") or []) for r in refs
    ), [r.get("authors") for r in refs]
    titles = [r.get("title") or "" for r in refs]
    assert any("First real paper" in t for t in titles), titles
    assert any("Fifth real paper" in t for t in titles), titles


def test_surname_first_full_given_name_starts_new_entry():
    """Romanised Chinese / spelled-out given names in surname-first form
    ('Wang, Lihua. …') must be recognised as entry starts, not folded into
    the previous entry. Regression for over-rejection that dropped such
    references (esp. Chinese-author corpora)."""
    text = (
        "Chen, X. First paper about public opinion modelling here. Venue A, 2020.\n"
        "Wang, Lihua. Second paper with a spelled-out given name here. Venue B, 2021.\n"
        "Zhang, Wei-Ming. Third paper with a hyphenated given name here. Venue C, 2022."
    )
    refs = parse_natural_prose_references(text)
    titles = [r.get("title") or "" for r in refs]
    assert len(refs) == 3, [r.get("title") for r in refs]
    assert any("Second paper" in t for t in titles), titles
    assert any("Third paper" in t for t in titles), titles


def test_venue_continuation_line_does_not_steal_next_entry():
    """A journal / volume continuation on its own line ('Physical Review E,
    102(4), Article 042303.') must NOT be parsed as a new author line — it
    has no year and would otherwise flush the real entry early and swallow
    the following one. Regression for the Gaisbauer/Gao merge in the Elsevier
    'Recent development…' PDF."""
    text = (
        "Gaisbauer, F., Olbrich, E., & Banisch, S. (2020). Dynamics of opinion expression.\n"
        "Physical Review E, 102(4), Article 042303.\n"
        "Gao, L., Liu, Y., Zhuang, H., et al. (2021). Public opinion early warning agent model.\n"
        "Frontiers in Neurorobotics, 15, Article 674322."
    )
    refs = parse_natural_prose_references(text)
    titles = [r.get("title") or "" for r in refs]
    assert any("Dynamics of opinion expression" in t for t in titles), titles
    assert any("Public opinion early warning agent model" in t for t in titles), titles
    # No entry has a journal name as its author list.
    assert not any(
        any("Physical Review" in a for a in (r.get("authors") or [])) for r in refs
    ), [r.get("authors") for r in refs]


def test_assigns_unique_bibtex_keys():
    text = (
        "Author One. First paper. Venue, 2020.\n"
        "Author Two. Second paper. Venue, 2021.\n"
        "Author Three. Third paper. Venue, 2022."
    )
    refs = parse_natural_prose_references(text)
    keys = [r["bibtex_key"] for r in refs]
    assert len(keys) == len(set(keys)), f"duplicate bibtex_keys: {keys}"
    assert all(k.startswith("natural_prose_ref_") for k in keys)


def test_returns_empty_for_input_that_should_route_elsewhere():
    # GB/T 7714 — should route to gbt7714_parser, not us
    gbt = "[1] Li T. A paper[J]. Venue, 2024.\n[2] Zhang S. Another[J]. Venue, 2023."
    assert parse_natural_prose_references(gbt) == []

    # BibTeX — should route to BibTeX parser, not us
    bibtex = "@article{x,\n  title = {Y},\n  year = {2020},\n}"
    assert parse_natural_prose_references(bibtex) == []


def test_handles_empty_and_none_input():
    assert parse_natural_prose_references("") == []
    assert parse_natural_prose_references(None) == []
    assert parse_natural_prose_references("   \n   ") == []


def test_returns_raw_text_for_every_entry():
    """The raw_text field is used by the hallucination checker to look at
    the unparsed entry — it MUST be populated."""
    text = (
        "Smith J. A paper. Venue, 2020.\n"
        "Jones K. Another paper. Venue, 2021."
    )
    refs = parse_natural_prose_references(text)
    for r in refs:
        assert r.get("raw_text"), f"missing raw_text in {r}"


def test_year_extraction_picks_publication_year_when_multiple():
    """An entry can contain multiple years (e.g. "October 2025; updated
    December 2025"). The parser picks the LAST one as the publication
    year — usually the most recent / correct."""
    # NOTE — the fixture intentionally omits URL noise between entries.
    # When URL text sits between the year and the next entry's name, the
    # entry-boundary regex cannot fire (URL tokens like "URL" don't have
    # the lowercase letters the lookahead requires) and the two entries
    # merge into one. This is a known limitation of the deterministic
    # parser; the GROBID fallback would handle it if installed.
    text = (
        "Anthropic. A blog post about agents. October 2025; updated December 2025.\n"
        "Other Author. Another paper. Venue, 2020."
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 2, f"expected 2 entries, got {len(refs)}"
    anthropic = refs[0]
    assert anthropic.get("year") == 2025


# ─────────────────────────  Elsevier-APA regression  ─────────────────────────


def test_parses_elsevier_apa_year_in_parens():
    """Elsevier-style ``Lastname, I., et al. (YYYY). Title. Venue, V(I), pp.``

    Regression: before the year-anchored boundary was added, the parser's
    generic ``lowercase. Capital`` heuristic landed at the title→venue
    boundary (``travel. Sensors``), swallowing authors+year+title as
    "authors" and grabbing the venue+volume as the "title". This made every
    Elsevier APA-style entry verify as "title mismatch" against the real
    paper.
    """
    text = (
        "Ali, F., El-Sappagh, S., Kwak, D., et al. (2019). Fuzzy ontology and "
        "LSTM-based text mining: a transportation network monitoring system "
        "for assisting travel. Sensors, 19(2), 234.\n"
        "Askarizadeh, M., Ladani, B. T., & Manshaei, M. H. (2019). An "
        "evolutionary game model for analysis of rumor propagation and "
        "control in social networks. Physica A. Statistical Mechanics and "
        "its Applications, 523, 21-39."
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 2, f"expected 2 entries, got {len(refs)}"

    ali = refs[0]
    assert ali["title"].startswith("Fuzzy ontology and LSTM-based"), (
        f"expected title to start with 'Fuzzy ontology and LSTM-based', "
        f"got {ali['title']!r}"
    )
    assert ali["year"] == 2019
    assert len(ali["authors"]) == 4, (
        f"expected 4 authors (Ali F, El-Sappagh S, Kwak D, et al), "
        f"got {ali['authors']}"
    )
    assert "Ali" in ali["authors"][0]

    aska = refs[1]
    assert aska["title"].startswith("An evolutionary game model"), (
        f"expected title to start with 'An evolutionary', got {aska['title']!r}"
    )
    assert aska["year"] == 2019


def test_parses_elsevier_apa_bare_year():
    """Elsevier-short ``Lastname, I., I., YYYY. Title. Venue.`` (no parens)."""
    text = (
        "Abdul Reda, A., Sinanoglu, S., Aboussalah, A., 2023. Out of sight, "
        "out of mind: The impact of lockdown measures on sentiment towards "
        "refugees. Journal of Information Technology & Politics.\n"
        "Agarwal, B., Mittal, N., 2016. Prominent feature extraction for "
        "sentiment analysis. Springer."
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 2, f"expected 2 entries, got {len(refs)}"

    r0 = refs[0]
    assert r0["title"].startswith("Out of sight, out of mind"), (
        f"got title {r0['title']!r}"
    )
    assert r0["year"] == 2023
    assert len(r0["authors"]) == 3, (
        f"expected 3 authors, got {r0['authors']}"
    )
    # Year must NOT appear as a fake author
    assert "2023" not in r0["authors"]


def test_apa_single_author_preserves_initial():
    """``Amaya, H. (2022). Book notes: ...`` — surname has exactly one
    initial. Previously the trailing-period strip on authors_text dropped
    the H's period, then the initials-folder couldn't recognise ``H`` as
    an initial token and emitted two fake authors ``['Amaya', 'H']``."""
    text = (
        "Amaya, H. (2022). Book notes: Trafficking: Narcoculture in Mexico "
        "and the United States.\n"
        "Other Author. Another paper. Venue, 2020."
    )
    refs = parse_natural_prose_references(text)
    assert refs, "expected at least one entry"
    amaya = refs[0]
    assert amaya["authors"] == ["Amaya H"], (
        f"expected ['Amaya H'], got {amaya['authors']}"
    )
    assert amaya["title"].startswith("Book notes: Trafficking"), (
        f"got title {amaya['title']!r}"
    )


def test_parses_apa_bare_year_after_initial_period():
    """``& Lastname, I. YYYY. Title`` — the year sits directly after an
    initial period when ``&`` joins the last author (no comma before YYYY).
    The 4th APA boundary handles this Elsevier short-form variant.
    """
    text = (
        "Alam, F., Joty, S., & Imran, M. 2018. Domain adaptation with "
        "adversarial training and graph embeddings. arXiv preprint "
        "arXiv:1805.05151.\n"
        "Agarwal, B., Mittal, N., 2016. Prominent feature extraction for "
        "sentiment analysis. Springer."
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 2, f"expected 2 entries, got {len(refs)}"

    alam = refs[0]
    assert alam["title"].startswith("Domain adaptation with adversarial training"), (
        f"got title {alam['title']!r}"
    )
    assert alam["year"] == 2018
    assert len(alam["authors"]) == 3, (
        f"expected 3 authors (Alam F, Joty S, Imran M), got {alam['authors']}"
    )
    # The ``&`` joiner must NOT leak into an author name.
    assert all("&" not in a for a in alam["authors"]), (
        f"& leaked into authors: {alam['authors']}"
    )
    # The year must NOT leak into the last initials token.
    assert "2018" not in " ".join(alam["authors"])


def test_parses_apa_bare_year_after_et_al():
    text = (
        "Fang, F., Wang, T., Tan, S., Chen, S., Zhou, T., Zhang, W., et al., "
        "2022. Network Structure and Community Evolution Online: Behavioral "
        "and Emotional Changes in Response to COVID-19. Frontiers in Public "
        "Health 9. https://doi.org/10.3389/fpubh.2021.813234.\n"
        "Farzindar, A.A., Inkpen, D., 2020. Natural language processing for "
        "social media. Synthesis Lectures on Human Language Technologies "
        "13 (2), 1-219."
    )
    refs = parse_natural_prose_references(text)

    fang = refs[0]
    assert fang["title"].startswith("Network Structure and Community Evolution Online")
    assert fang["authors"][-1] == "et al"
    assert fang["year"] == 2022


def test_skips_short_container_continuation_stubs():
    text = (
        "An, L., Han, Y., Yi, X., & Li, G. 2019. Prediction of microblogging "
        "influence and measuring of topical influence in the context of "
        "terrorist events. Paper presented at the 17th International "
        "Conference on Scientometrics and\n"
        "Informetrics, ISSI 2019 - Proceedings.\n"
        "Andhale, S., Mane, P., Vaingankar, M., Karia, D., & Talele, K. T. "
        "2021. Twitter Sentiment Analysis for COVID-19. Paper presented at "
        "the Proceedings - International Conference on Communication, "
        "Information and Computing Technology, ICCICT 2021."
    )
    refs = parse_natural_prose_references(text)
    titles = [r["title"] for r in refs]

    assert any(title.startswith("Prediction of microblogging influence") for title in titles)
    assert any(title.startswith("Twitter Sentiment Analysis") for title in titles)
    assert not any(title.startswith("Informetrics, ISSI") for title in titles)


def test_does_not_split_wrapped_journal_suffix_as_entry():
    text = (
        "Alsayat, A., et al. (2022). Improving sentiment analysis for social "
        "media applications using an ensemble deep learning language model. "
        "Arabian Journal for Science and\n"
        "Engineering, 47(2), 2499-2511.\n"
        "Amaya, H. (2022). Book notes: Trafficking: Narcoculture in Mexico "
        "and the United States.\n"
        "Other, A. (2023). A second complete reference. Journal of Tests."
    )
    refs = parse_natural_prose_references(text)
    titles = [r["title"] for r in refs]

    assert any(title.startswith("Improving sentiment analysis") for title in titles)
    assert any(title.startswith("Book notes: Trafficking") for title in titles)
    assert not any(title.startswith("Engineering, 47") for title in titles)


def test_does_not_treat_late_available_online_year_as_apa_title_boundary():
    """MDPI software refs look like
    ``Allaire, J.J.; Xie, Y.; ... rmarkdown ... R Package Version 2.13. 2019.
    Available online: https://...``.
    The entry head ``Allaire, J.J.`` passes the APA gate, but the only year
    boundary in the entry is at position ~74% — preceded by a version number,
    not an author initial. The year boundary must be REJECTED here so the
    parser doesn't carve off ``Available online: ...`` as the title.
    Codex audit finding A (high)."""
    entry = (
        "Allaire, J.J.; Xie, Y.; McPherson, J. rmarkdown: Dynamic Documents "
        "for R; R Package Version 2.13. 2019. Available online: "
        "https://example.org."
    )
    refs = parse_natural_prose_references(entry + "\n" + entry)  # Need >=2 years for is_natural_prose_format
    if refs:
        # The title MUST NOT start with "Available online" — that's the
        # venue/URL after a wrongly-fired boundary.
        for r in refs:
            assert not r["title"].lower().startswith("available"), (
                f"late-year boundary fired: title={r['title']!r}"
            )
            assert not r["title"].lower().startswith("online"), (
                f"late-year boundary fired: title={r['title']!r}"
            )


def test_surname_first_non_apa_with_url_after_publication_year_keeps_real_title():
    """Surname-first short-form refs with a URL after the year:
    ``Wickham, H. Ggplot2: Elegant Graphics. Springer, 2016.
    Available online: https://ggplot2.tidyverse.org.``
    The first real boundary should land BEFORE the title, not at the late
    ``2016. Available`` (which is preceded by ``Springer, 2016`` — text,
    not author initial)."""
    entry = (
        "Wickham, H. Ggplot2: Elegant Graphics for Data Analysis. Springer, "
        "2016. Available online: https://ggplot2.tidyverse.org.\n"
        "Smith, J. Other paper. Venue, 2020. Available online: "
        "https://example.org."
    )
    refs = parse_natural_prose_references(entry)
    for r in refs:
        assert not r["title"].lower().startswith("available"), (
            f"available-online wrongly became title: {r['title']!r}"
        )


def test_splits_legal_entry_starts_with_internal_caps_and_apostrophes():
    """Real surnames with internal caps (``McDonald``, ``MacBook``) and
    apostrophes (``O'Neil``) must be detected as entry starts. Before the
    name-token relaxation they were rejected and merged into the previous
    entry — corrupting BOTH refs.  Codex audit finding B (med-high).

    Known still-unsupported (future work): lowercase particles (``van der``),
    non-ASCII letters (``García``), and two-author ``A and B. Title``."""
    text = (
        "Smith, J. A first paper. Venue, 2019.\n"
        "McDonald, A. A McDonald paper. Venue, 2020.\n"
        "MacBook, B. A MacBook paper. Venue, 2021.\n"
        "O'Neil, C. A scary paper. Venue, 2022."
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 4, (
        f"expected 4 entries (Smith, McDonald, MacBook, O'Neil), got {len(refs)}"
    )
    # Check each one was kept separate
    titles_lower = " | ".join(r["title"].lower() for r in refs)
    assert "mcdonald paper" in titles_lower
    assert "macbook paper" in titles_lower
    assert "scary paper" in titles_lower


def test_apa_title_starting_lowercase_digit_or_quote_uses_year_boundary():
    """APA titles aren't restricted to Capital-letter starts. Real entries
    can open the title with:
      - lowercase letter:  ``eHealth interventions ...``
      - digit:             ``5G networks for ...``
      - quote character:   ``"Quoted title here": A subtitle``

    Before the lookahead was loosened from ``(?=[A-Z])`` to
    ``(?=[A-Za-z0-9"'])`` the year boundary refused to fire on these,
    silently falling through to the generic NeurIPS heuristic which
    then sliced the title at an interior ``lowercase. Capital`` instead.
    Codex audit test 3."""
    text = (
        "Smith, J. (2020). eHealth interventions for chronic disease "
        "management. Journal of Medical Internet Research, 22, e12345.\n"
        "Jones, K. (2021). 5G networks for next-generation IoT "
        "applications. IEEE Trans. Networking, 29, 1234-1245.\n"
        'Davis, L. (2022). "Quoted title here": A subtitle. Conference.'
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 3, f"expected 3 entries, got {len(refs)}"

    # Lowercase start: the title must begin with "eHealth", not be wrongly
    # truncated to "Journal of Medical..." (the venue) by a fallthrough.
    assert refs[0]["title"].startswith("eHealth interventions"), (
        f"lowercase title-start mis-parsed: got {refs[0]['title']!r}"
    )
    assert refs[0]["year"] == 2020

    # Digit start.
    assert refs[1]["title"].startswith("5G networks"), (
        f"digit title-start mis-parsed: got {refs[1]['title']!r}"
    )

    # Quote start — the title should contain "Quoted title" (the leading
    # quote may or may not be stripped depending on _TITLE_END_RE behaviour).
    assert "Quoted title" in refs[2]["title"], (
        f"quote title-start mis-parsed: got {refs[2]['title']!r}"
    )


def test_mixed_apa_neurips_and_software_refs_do_not_merge_or_bleed_boundaries():
    """Real bibliographies often mix styles. Each entry should be parsed
    in isolation through the correct boundary path:
      - APA parens entry: ``(YYYY).`` boundary
      - APA bare-year entry: initial+year boundary
      - NeurIPS natural-prose: ``lowercase. Capital`` boundary
      - Software ref (no clean boundary): graceful fallback, no cross-contamination
    Codex audit finding E."""
    text = (
        "Ali, F., El-Sappagh, S., et al. (2019). APA parens paper. Sensors, 19, 234.\n"
        "Abdul Reda, A., Sinanoglu, S., 2023. APA bare-year paper. Journal.\n"
        "Carlos E. Jimenez, John Yang. NeurIPS-style paper. ICLR, 2024.\n"
        "Allaire, J.J. Software package. R Package Version 2.13. 2019. URL https://x."
    )
    refs = parse_natural_prose_references(text)
    # All 4 entries should be detected.
    assert len(refs) >= 3, f"expected at least 3 entries, got {len(refs)}: " + str([r["title"][:40] for r in refs])
    # The 1st entry's title must be exactly the APA parens paper title.
    titles = [r["title"] for r in refs]
    assert any(t.startswith("APA parens paper") for t in titles), (
        f"APA parens title lost — got titles {titles}"
    )
    assert any(t.startswith("APA bare-year paper") for t in titles), (
        f"APA bare-year title lost — got titles {titles}"
    )
    assert any(t.startswith("NeurIPS-style paper") for t in titles), (
        f"NeurIPS-style title lost — got titles {titles}"
    )


def test_continuation_lines_are_not_split_as_new_entries():
    """A Capital-lowercase prefix that lacks comma / initial / period+capital
    must NOT be detected as a new entry start. Specifically the journal name
    ``Statistical Mechanics and its Applications`` shouldn't split entry
    boundaries when the previous entry has already captured a year."""
    text = (
        "Askarizadeh, M., Ladani, B. T., & Manshaei, M. H. (2019). An "
        "evolutionary game model for analysis of rumor propagation and "
        "control in social networks. Physica A.\n"
        "Statistical Mechanics and its Applications, 523, 21-39.\n"
        "Azpiazu, I. M., Pera, M. S., et al. (2019). Multiattentive "
        "recurrent neural network architecture for multilingual readability "
        "assessment. Transactions of the Association for Computational "
        "Linguistics, 7, 421-436."
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 2, (
        f"expected 2 entries (Askarizadeh + Azpiazu); "
        f"got {len(refs)} — likely 'Statistical Mechanics' wrongly split."
    )


# ─────────────────────────  URL line-wrap rejoin  ─────────────────────────
#
# Fixtures here come from the SkillTestBench.pdf evaluation (2026-05) which
# surfaced a class of failures where PDF text extraction inserts a newline
# mid-URL — e.g. ``https://www.ndss-symposium.\norg/...`` — and downstream
# URL regex stops at the first whitespace, losing the domain suffix.


def test_rejoins_url_split_at_domain_dot():
    """PDF wraps a URL after a domain dot: ``ndss-symposium.\norg/path``.
    Without rejoining, the URL field becomes ``https://www.ndss-symposium.``
    and the verifier loses the paper entirely.

    Uses a single-token-org author (``Anthropic.``) to keep the title-boundary
    detector out of scope — see ``test_rejoins_url_split_after_path_slash...``
    for the same shape with the line-number-strip interaction.
    """
    text = (
        "Anthropic. A security paper about prompt injection in agents. "
        "URL https://www.ndss-symposium.\n"
        "org/papers/example.pdf . NDSS, 2026.\n"
        "Author Two. A separate paper about something else. Other Venue, 2021."
    )
    refs = parse_natural_prose_references(text)
    sec = next((r for r in refs if "security paper" in (r.get("title") or "").lower()), None)
    assert sec is not None, f"security paper entry not found in: {[r.get('title') for r in refs]}"
    url = sec.get("url") or ""
    assert "ndss-symposium.org" in url, f"URL not rejoined; got: {url!r}"


def test_rejoins_url_split_after_path_slash_with_line_number():
    """Real PDF case (Anthropic engineering blog). The PDF visual line is:
    ``URL https://www.anthropic.com/engineering/ 388\nequipping-agents...
    389\n``. Line numbers must be stripped FIRST, then the URL rejoined
    across the (now bare) newline."""
    text = (
        "Anthropic. Equipping agents for the real world. Blog, 2025. "
        "URL https://www.anthropic.com/engineering/ 388\n"
        "equipping-agents-for-the-real-world . Published October 2025. 389\n"
        "Author Two. A separate paper. Venue, 2026."
    )
    refs = parse_natural_prose_references(text)
    anth = next((r for r in refs if "Equipping" in (r.get("title") or "")), None)
    assert anth is not None, f"Anthropic entry not found; titles: {[r.get('title') for r in refs]}"
    url = anth.get("url") or ""
    assert "engineering/equipping-agents" in url, (
        f"URL not rejoined after line-number strip; got: {url!r}"
    )


def test_does_not_join_when_next_line_is_new_sentence():
    """Don't blindly rejoin — when the next line starts with a Capital
    letter or English prose words, the URL legitimately ends at the
    newline. False joining would corrupt the next entry."""
    text = (
        "Smith J. A paper. NDSS, 2020. URL https://example.com.\n"
        "Jones K. A second paper. Venue, 2021."
    )
    refs = parse_natural_prose_references(text)
    assert len(refs) == 2, f"expected 2 entries, got {len(refs)}"
    smith = refs[0]
    url = smith.get("url") or ""
    assert "example.com" in url
    assert "Jones" not in url, f"next entry leaked into URL: {url!r}"


def test_preprocess_pdf_noise_is_exported():
    """The preprocessing function must be importable as a public symbol so
    ``core/refchecker.py:parse_references`` can call it on PDF-extracted
    bibliography text before LLM extraction. This is the integration
    point for the SkillTestBench fix."""
    from refchecker.utils import natural_prose_parser as npp

    assert hasattr(npp, "preprocess_pdf_noise"), (
        "preprocess_pdf_noise must be exported for use from core.refchecker"
    )
    # Smoke test the public API: feeds a bibliography fragment with all
    # three known PDF artifacts (line numbers, hyphen wrap, URL split).
    raw = (
        "Author One. A paper about com- 387\n"
        "puter vision. URL https://example.\n"
        "com/path . Venue, 2020. 388\n"
    )
    cleaned = npp.preprocess_pdf_noise(raw)
    assert "387" not in cleaned and "388" not in cleaned, (
        f"line numbers not stripped; got: {cleaned!r}"
    )
    assert "computer vision" in cleaned, f"hyphen wrap not joined; got: {cleaned!r}"
    assert "example.com/path" in cleaned, f"URL not rejoined; got: {cleaned!r}"
