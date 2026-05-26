"""Regression: the benchmark fixture must never be mutated by the parse path.

Background
----------
A historical concern existed that running the verify_reference benchmark
(``benchmarks/verify_reference_baseline.py``) could silently rewrite the
fixture file ``tests/data/benchmark_refs.bib``.  In particular, four entries
carry deliberately-invalid DOIs under the unassigned ``10.0000/...`` prefix,
and any future DOI sanitizer that decided to "clean" those out by writing
the parsed bibliography back to disk would be a subtle, hard-to-spot
correctness bug for everyone running the benchmark.

This test locks down the invariant that the parse path is *side-effect
free* with respect to the source ``.bib`` file: parsing the fixture (via
either :func:`benchmarks.verify_reference_baseline.load_references` or
:func:`refchecker.utils.bibtex_parser.parse_bibtex_references`) must leave
the file byte-identical.

The test deliberately does NOT execute the full benchmark end-to-end — no
network, no API calls — because the goal is to pin down the *parse*
component which is the only plausible place such a write-back could be
introduced.
"""

from __future__ import annotations

import hashlib
import importlib
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
FIXTURE_PATH = REPO_ROOT / "tests" / "data" / "benchmark_refs.bib"

# Make both the project root (for ``benchmarks``) and ``src`` importable
# when this test file is run in isolation.  ``tests/conftest.py`` already
# inserts ``src`` for the regular suite, but the benchmark module lives
# under the repo root rather than under ``src``.
for path in (str(REPO_ROOT), str(SRC_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)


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


class TestBenchmarkFixtureImmutability:
    """Pin the benchmark fixture against silent in-place mutation."""

    def test_load_references_does_not_mutate_fixture(self, fixture_path: Path) -> None:
        """``load_references`` must not touch the file it was given.

        The benchmark runner reads the fixture once via ``read_text`` and
        passes the resulting *string* through ``parse_bibtex_references``.
        Neither call should reach back out to the filesystem.
        """
        before = _sha256(fixture_path)

        load_references = importlib.import_module(
            "benchmarks.verify_reference_baseline"
        ).load_references
        refs = load_references(fixture_path)

        after = _sha256(fixture_path)

        assert refs, "Fixture parsed to zero references — sanity check failed"
        assert before == after, (
            "benchmarks.verify_reference_baseline.load_references mutated the "
            f"fixture file {fixture_path}.  Before sha256={before}, after "
            f"sha256={after}.  The parse path must be side-effect-free."
        )

    def test_parse_bibtex_references_does_not_mutate_fixture(
        self, fixture_path: Path
    ) -> None:
        """``parse_bibtex_references`` operates on a string — it must never
        write back to disk even when handed a file's contents.

        This guards against a future regression where a DOI/URL sanitizer
        or normalizer inside the parser starts persisting "cleaned" entries
        to the original file.
        """
        before = _sha256(fixture_path)
        text = fixture_path.read_text(encoding="utf-8")

        parse_bibtex_references = importlib.import_module(
            "refchecker.utils.bibtex_parser"
        ).parse_bibtex_references
        refs = parse_bibtex_references(text)

        after = _sha256(fixture_path)

        assert refs, "Parser returned zero references — sanity check failed"
        # The fixture currently ships with 39 deterministic entries; the
        # benchmark relies on that count so we assert it here too.  If the
        # fixture intentionally grows or shrinks, update this constant.
        assert len(refs) == 39, (
            f"Expected 39 parsed entries, got {len(refs)}.  Either the "
            "fixture changed deliberately (update this assertion) or the "
            "parser dropped entries silently."
        )
        assert before == after, (
            "parse_bibtex_references mutated the source fixture file "
            f"{fixture_path}.  Before sha256={before}, after sha256={after}. "
            "The parser must operate purely on the in-memory string and "
            "never write back to disk."
        )

    def test_invalid_prefix_dois_are_preserved_in_parsed_output(
        self, fixture_path: Path
    ) -> None:
        """The four invalid-prefix DOIs must round-trip through the parser.

        These DOIs use the unassigned ``10.0000/...`` registrar prefix and
        are syntactically valid but semantically reserved.  If a sanitizer
        ever decides to drop them from the parsed dict, this assertion
        will surface that behaviour before it has a chance to corrupt the
        fixture on disk via some downstream write-back path.
        """
        text = fixture_path.read_text(encoding="utf-8")
        parse_bibtex_references = importlib.import_module(
            "refchecker.utils.bibtex_parser"
        ).parse_bibtex_references
        refs = parse_bibtex_references(text)

        by_key = {ref.get("bibtex_key"): ref for ref in refs}
        expected_dois = {
            "fake2025quantum_citations": "10.0000/fake.quantum.2025",
            "fake2019sparse_retraining": "10.0000/fake.pruning.2019",
            "fake2017goodfellow_rl": "10.0000/fake.goodfellow.rl",
            "fake2019self_organizing_transformers":
                "10.0000/fake.self.organizing.transformers",
        }
        for key, expected_doi in expected_dois.items():
            assert key in by_key, (
                f"Entry {key!r} missing from parsed output — fixture or "
                "parser changed unexpectedly."
            )
            assert by_key[key].get("doi") == expected_doi, (
                f"Invalid-prefix DOI for {key!r} was rewritten by the "
                f"parser: expected {expected_doi!r}, got "
                f"{by_key[key].get('doi')!r}."
            )
