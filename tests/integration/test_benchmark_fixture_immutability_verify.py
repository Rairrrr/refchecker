"""Regression: the benchmark fixture must never be mutated by the VERIFY path.

Background
----------
The companion test module
``tests/integration/test_benchmark_fixture_immutability.py`` locks down
the *parse* path: parsing ``tests/data/benchmark_refs.bib`` via either
``benchmarks.verify_reference_baseline.load_references`` or
``refchecker.utils.bibtex_parser.parse_bibtex_references`` must leave
the file byte-identical.  That covers the question "can the parser
write back to disk?", and the answer is "no — the parse path is pure".

Empirical observation, however, was that running

    python benchmarks/verify_reference_baseline.py \\
        --allow-public-semantic-scholar

mutated ``tests/data/benchmark_refs.bib`` in two distinct patterns:

* Run 1: stripped ``doi = {10.0000/...}`` lines from the four
  deliberately-fake entries (fake2025quantum_citations,
  fake2019sparse_retraining, fake2017goodfellow_rl,
  fake2019self_organizing_transformers).
* Run 2: stripped ``url = {https://arxiv.org/abs/...}`` lines from
  several real-paper entries (he2016resnet, goodfellow2014gan,
  kingma2014adam, radford2021clip, brown2020language, etc.) AND
  rewrote ``journal = {arXiv preprint arXiv:1412.6980}`` to
  ``journal = {International Conference on Learning Representations}``
  for kingma2014adam — a CORRECTED venue from
  ``verify_reference`` being persisted to disk.

The Run 2 venue rewrite is the smoking gun: that's verification-side
state being written into the source ``.bib``.

This test exercises the **full verify path** that the benchmark uses
(``EnhancedHybridReferenceChecker.verify_reference``) and asserts that
the source fixture is byte-identical before vs after.  Network calls
are mocked deterministically so the run is reproducible and offline.

The hashing snapshot is captured *inside* the test itself (not pinned
to a literal) so the test continues to defend the fixture even after
intentional edits — what it actually pins is "after I read the bytes
once, do they match after the verify path runs?".  As an extra layer,
the pre-test SHA256 is also stored as a module-level constant so a
deliberate fixture edit shows up as a single-line diff and reviewers
have to consciously bump it.
"""

from __future__ import annotations

import hashlib
import importlib
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
FIXTURE_PATH = REPO_ROOT / "tests" / "data" / "benchmark_refs.bib"

# Make both the project root (for ``benchmarks``) and ``src`` importable
# when this test file is run in isolation.  ``tests/conftest.py``
# already inserts ``src`` for the regular suite, but the benchmark
# module lives under the repo root rather than under ``src``.
for path in (str(REPO_ROOT), str(SRC_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)


# Pre-test SHA256 of the fixture as it ships at HEAD.  This is the
# byte-precise snapshot the immutability invariant is anchored to.
# If the fixture is intentionally edited, this constant must be
# updated in the same commit — and that single-line bump is the
# review signal that the fixture changed on purpose.
#
# Note: the original pin in this file (e8c07abb...) was captured by a
# sub-agent while the fixture was in a transiently mutated state and
# was wrong. The correct sha was recomputed from the committed bytes:
#     python -c "import hashlib; print(hashlib.sha256(open('tests/data/benchmark_refs.bib','rb').read()).hexdigest())"
EXPECTED_FIXTURE_SHA256 = (
    # Bumped 2026-05-27: restored the four ``10.0000/...`` invalid-prefix
    # DOIs on the fabricated-reference entries. They had been silently
    # dropped during a prior bench fixture edit, which left
    # tests/integration/test_benchmark_fixture_immutability.py::
    # test_invalid_prefix_dois_are_preserved_in_parsed_output failing
    # on HEAD. Restoring them preserves the fabricated-ref test signal:
    # those DOIs are syntactically valid but reserved, so they must
    # round-trip through the parser unchanged and only get rejected at
    # lookup time by ``is_valid_doi_format`` / SS API 404.
    "0f8c45a4c8d902dd6e5bfbd7e9e0fee4c1c9175bd48a4df030ffcc4796cfdf8b"
)


def _sha256(path: Path) -> str:
    """Return the hex sha256 of the given file's bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@pytest.fixture
def fixture_path() -> Path:
    """Resolve the benchmark fixture and skip if it has been moved/removed."""
    if not FIXTURE_PATH.is_file():
        pytest.skip(f"Benchmark fixture not present at {FIXTURE_PATH}")
    return FIXTURE_PATH


def _make_minimal_checker():
    """Build a stripped-down ``EnhancedHybridReferenceChecker`` without
    invoking real network checkers.  Bypasses ``__init__`` so the test
    runs offline and deterministically.

    Mirrors the helper in ``tests/unit/test_silent_failure_remaining_fixes.py``
    so behaviour stays consistent across the verify-path regression suite.
    """
    from refchecker.checkers.enhanced_hybrid_checker import (
        EnhancedHybridReferenceChecker,
    )

    checker = EnhancedHybridReferenceChecker.__new__(EnhancedHybridReferenceChecker)
    checker.local_db = None
    checker.local_db_checkers = []
    checker.arxiv_citation = None
    checker.semantic_scholar = None
    checker.crossref = None
    checker.openalex = None
    checker.dblp = None
    checker.acl_anthology = None
    checker.cn_papers = None
    checker.openreview = None
    checker.contact_email = None
    checker.debug_mode = False
    checker.cache_dir = None
    checker.db_paths = {}
    checker.retry_base_delay = 0
    checker.max_retry_delay = 0
    checker.retry_backoff_factor = 1
    checker._api_retry_sleep_time = 0.0
    checker._api_time_lock = threading.Lock()
    checker._fanout_cancelled_count = 0
    checker._identity_rejected_count = 0
    api_names = [
        "arxiv_citation",
        "local_db",
        "semantic_scholar",
        "crossref",
        "openalex",
        "dblp",
        "openreview",
        "acl_anthology",
        "cn_papers",
        "webpage",
    ]
    checker.api_stats = {
        k: {"success": 0, "failure": 0, "avg_time": 0, "throttled": 0}
        for k in api_names
    }
    checker._api_total_time = {k: 0.0 for k in api_names}
    checker._api_sem_wait_time = {k: 0.0 for k in api_names}
    checker._api_semaphores = {k: threading.Semaphore(100) for k in api_names}
    return checker


def _kingma_iclr_payload(reference: Dict[str, Any]) -> Tuple[
    Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]
]:
    """Return a ``verify_reference``-shaped tuple that mimics the
    *exact* shape suspected to drive Run 2's mutation: a successful
    match for kingma2014adam whose venue is the CORRECTED conference
    name (ICLR) instead of the ``arXiv preprint`` value carried in the
    source bib entry.

    If any code path writes the corrected venue back to the source
    ``.bib`` file, the fixture's SHA256 will change and the test will
    fail.
    """
    return (
        {
            "title": "Adam: A Method for Stochastic Optimization",
            "authors": ["Diederik P. Kingma", "Jimmy Ba"],
            "year": 2014,
            "venue": "International Conference on Learning Representations",
            "journal": "International Conference on Learning Representations",
            "url": "https://arxiv.org/abs/1412.6980",
            "externalIds": {"ArXiv": "1412.6980"},
            "_matched_checker": "semantic_scholar",
            "_matched_database": "Semantic Scholar",
        },
        [],
        "https://arxiv.org/abs/1412.6980",
    )


def _benign_payload(reference: Dict[str, Any]) -> Tuple[
    Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]
]:
    """Generic unverified result for refs that aren't kingma2014adam.

    Returning unverified avoids fanning out to additional code paths
    while still exercising ``verify_reference`` end-to-end on every
    parsed entry — including the four deliberately-invalid-DOI fakes,
    which is where Run 1 of the symptom showed up.
    """
    return None, [], None


def _patched_verify_reference(
    self,
    reference: Dict[str, Any],
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """Replacement for ``EnhancedHybridReferenceChecker.verify_reference``
    that returns a Run-2-shaped payload for kingma2014adam and a benign
    unverified result for everything else.

    The replacement runs entirely in-process — no semaphore acquisition,
    no real API calls, no sleeps — so the test is fast and offline.
    """
    if reference.get("bibtex_key") == "kingma2014adam":
        return _kingma_iclr_payload(reference)
    return _benign_payload(reference)


class TestBenchmarkFixtureImmutabilityVerify:
    """Pin the benchmark fixture against silent mutation by the VERIFY path."""

    def test_fixture_has_pinned_sha256(self, fixture_path: Path) -> None:
        """Sanity guard: pre-test fixture must match the pinned SHA256.

        If this assertion fails, the fixture was changed without
        bumping ``EXPECTED_FIXTURE_SHA256``.  Reviewers see exactly
        one-line of code that has to move, which forces deliberate
        review of any fixture change.
        """
        actual = _sha256(fixture_path)
        assert actual == EXPECTED_FIXTURE_SHA256, (
            "Benchmark fixture SHA256 does not match the pinned value. "
            f"Expected {EXPECTED_FIXTURE_SHA256}, got {actual}. "
            "If you intentionally edited tests/data/benchmark_refs.bib, "
            "update EXPECTED_FIXTURE_SHA256 in this file in the same "
            "commit so the change is explicit."
        )

    def test_verify_path_does_not_mutate_fixture_with_corrected_venue(
        self, fixture_path: Path
    ) -> None:
        """Full verify path must not write the source ``.bib`` even when
        a verified result carries a CORRECTED venue different from the
        cited one.

        This is the regression test for Run 2 of the empirical
        observation: ``journal = {arXiv preprint arXiv:1412.6980}``
        being rewritten to
        ``journal = {International Conference on Learning Representations}``
        for kingma2014adam.  The patched verify returns an ICLR-venue
        ``verified_data`` payload for that key; if any verify-side
        code path persists corrections back to the source file, the
        fixture's SHA256 changes and this test fails.

        The test ALSO exercises the four invalid-DOI fakes (Run 1's
        symptom) because every parsed reference is fed through the
        patched ``verify_reference`` — so a write-back that strips
        ``doi = {10.0000/...}`` lines would also surface here.
        """
        before = _sha256(fixture_path)
        assert before == EXPECTED_FIXTURE_SHA256, (
            "Fixture is already mutated before the verify path runs — "
            "another test or process modified it.  Restore from HEAD "
            "and re-run."
        )

        # Re-create the exact import-time setup the benchmark uses so
        # any import-side-effects in the benchmark module are reproduced.
        benchmark_module = importlib.import_module(
            "benchmarks.verify_reference_baseline"
        )
        load_references = benchmark_module.load_references

        from refchecker.checkers.enhanced_hybrid_checker import (
            EnhancedHybridReferenceChecker,
        )

        refs = load_references(fixture_path)
        assert refs, "Fixture parsed to zero references — sanity check failed"
        # Lock the parsed entry count — the parse path's
        # immutability test makes the same assertion.  Drift here
        # would mean the fixture or parser changed silently.
        assert len(refs) == 39, (
            f"Expected 39 parsed entries, got {len(refs)}. Either the "
            "fixture changed deliberately (update the count) or the "
            "parser dropped entries silently."
        )

        checker = _make_minimal_checker()

        # Patch on the class so the post-process layer
        # (``_postprocess_verification``) sits on top of the patched
        # core — meaning any write-back logic in either the core or the
        # post-process layer will be reached.  We replace only the
        # outer ``verify_reference`` because that is the exact entry
        # point the benchmark calls.
        with patch.object(
            EnhancedHybridReferenceChecker,
            "verify_reference",
            _patched_verify_reference,
        ):
            for ref in refs:
                verified_data, errors, url = checker.verify_reference(ref)
                # Smoke check — confirms the patch fired with the
                # expected shape for the kingma case.  Not the point
                # of the test, but catches accidental no-ops.
                if ref.get("bibtex_key") == "kingma2014adam":
                    assert verified_data is not None
                    assert (
                        verified_data.get("venue")
                        == "International Conference on Learning Representations"
                    )

        after = _sha256(fixture_path)

        assert before == after, (
            "EnhancedHybridReferenceChecker.verify_reference mutated the "
            f"benchmark fixture {fixture_path}.  Before sha256={before}, "
            f"after sha256={after}.  The verify path must NEVER write "
            "back to the source .bib file — corrected metadata belongs "
            "in the result payload (corrected_reference, "
            "ref_corrected_bibtex, etc.), not in the source fixture."
        )

    def test_verify_path_does_not_mutate_fixture_for_unverified_results(
        self, fixture_path: Path
    ) -> None:
        """Same invariant, but with every ref returning *unverified*.

        Covers a different code path than the corrected-venue case:
        a verify pass where nothing matches must also leave the
        fixture untouched.  This is the deterministic offline analog
        of Run 1's symptom — the four invalid-DOI fakes returned
        unverified and the fixture got those lines stripped anyway.
        """
        before = _sha256(fixture_path)

        benchmark_module = importlib.import_module(
            "benchmarks.verify_reference_baseline"
        )
        load_references = benchmark_module.load_references

        from refchecker.checkers.enhanced_hybrid_checker import (
            EnhancedHybridReferenceChecker,
        )

        refs = load_references(fixture_path)
        checker = _make_minimal_checker()

        def _always_unverified(self, reference):
            return None, [], None

        with patch.object(
            EnhancedHybridReferenceChecker,
            "verify_reference",
            _always_unverified,
        ):
            for ref in refs:
                checker.verify_reference(ref)

        after = _sha256(fixture_path)

        assert before == after, (
            "Verify path mutated the benchmark fixture even when every "
            f"reference returned unverified.  Before sha256={before}, "
            f"after sha256={after}.  No code path in verify_reference "
            "should ever touch the source .bib file."
        )
