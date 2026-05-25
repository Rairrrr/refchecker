#!/usr/bin/env python3
"""
DBLP API Client for Reference Verification

DBLP is a curated computer science bibliography with excellent coverage of
conference papers (NeurIPS, ICML, ICLR, ACL, CVPR, etc.) — exactly the venues
most commonly hallucinated by LLMs.

The API is free, requires no key, and has generous rate limits.
See: https://dblp.org/faq/How+to+use+the+dblp+search+API
"""

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from refchecker.utils.text_utils import (
    clean_title_for_search,
    normalize_text,
)

logger = logging.getLogger(__name__)


def _normalize_for_comparison(text: str) -> str:
    """Lowercase, strip punctuation, and collapse whitespace for fuzzy title matching."""
    import re
    text = normalize_text(text).lower()
    text = re.sub(r'[^a-z0-9\s]', '', text)
    return re.sub(r'\s+', ' ', text).strip()


def _title_similarity(a: str, b: str) -> float:
    """Quick word-overlap Jaccard similarity between two normalized titles."""
    words_a = set(_normalize_for_comparison(a).split())
    words_b = set(_normalize_for_comparison(b).split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union)


class DBLPReferenceChecker:
    """Verify references against the DBLP computer science bibliography."""

    BASE_URL = 'https://dblp.org/search/publ/api'
    REQUEST_TIMEOUT = 15
    # DBLP asks for ≤1 req/s for unauthenticated clients
    MIN_REQUEST_INTERVAL = 1.1

    def __init__(self, email: Optional[str] = None):
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'User-Agent': 'RefChecker/1.0.0 (https://github.com/markrussinovich/refchecker)',
        })
        self._last_request_time = 0.0

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < self.MIN_REQUEST_INTERVAL:
            time.sleep(self.MIN_REQUEST_INTERVAL - elapsed)

    def _search(self, query: str, max_hits: int = 5) -> List[Dict[str, Any]]:
        from refchecker.utils.cache_utils import cached_api_response, cache_api_response
        cache_q = f"{query}|{max_hits}"
        hit = cached_api_response(getattr(self, 'cache_dir', None), 'dblp', 'search', cache_q)
        if hit is not None:
            return hit
        result = self._search_uncached(query, max_hits)
        cache_api_response(getattr(self, 'cache_dir', None), 'dblp', 'search', cache_q, result)
        return result

    def _search_uncached(self, query: str, max_hits: int = 5) -> List[Dict[str, Any]]:
        self._throttle()
        params = {
            'q': query,
            'format': 'json',
            'h': max_hits,
        }
        last_exc = None
        for attempt in range(2):
            try:
                resp = self.session.get(self.BASE_URL, params=params, timeout=self.REQUEST_TIMEOUT)
                self._last_request_time = time.time()
                resp.raise_for_status()
                data = resp.json()
                result = data.get('result', {})
                hits_wrapper = result.get('hits', {})
                hits = hits_wrapper.get('hit', [])
                return hits if isinstance(hits, list) else []
            except requests.exceptions.RequestException as exc:
                last_exc = exc
                if attempt == 0:
                    logger.debug(f'DBLP: search attempt {attempt+1} failed ({exc}), retrying...')
                    time.sleep(2)
        logger.debug(f'DBLP: search failed after retries: {last_exc}')
        raise last_exc

    def verify_reference(
        self, reference: Dict[str, Any]
    ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
        """Verify a reference against DBLP.

        Returns:
            (verified_data, errors, url) following the same contract as other checkers.
        """
        title = reference.get('title', '')
        if not title or len(title.strip()) < 5:
            return None, [], None

        search_title = clean_title_for_search(title)

        try:
            hits = self._search(search_title)
        except requests.exceptions.RequestException:
            return None, [{'error_type': 'api_failure',
                           'error_details': 'DBLP API request failed'}], None

        if not hits:
            logger.debug(f'DBLP: no results for "{search_title}"')
            return None, [], None

        # Score every hit and let the identity resolver pick the best one.
        # The resolver enforces the same hard-reject rules across all
        # checkers (see core/identity_resolver.py), replacing the bespoke
        # title-floor + last-name-overlap check we used to have here.
        ref_authors = reference.get('authors', [])
        scored_candidates: List[Tuple[float, Dict[str, Any]]] = []
        for hit in hits:
            info = hit.get('info', {})
            hit_title = info.get('title', '')
            sim = _title_similarity(title, hit_title)

            # Pre-extract author names so the resolver can apply Rule 2.
            authors_field = info.get('authors') or {}
            if not isinstance(authors_field, dict):
                authors_field = {}
            hit_authors_data = authors_field.get('author', [])
            if isinstance(hit_authors_data, dict):
                hit_authors_data = [hit_authors_data]
            hit_author_names = [a.get('text', '') if isinstance(a, dict) else str(a)
                                for a in hit_authors_data]
            # The resolver looks for 'authors' as a list of strings/dicts.
            candidate = dict(info)
            candidate['title'] = hit_title
            candidate['authors'] = hit_author_names
            # DBLP's 'year' is a string — coerce so Rule 4 year-proximity works.
            year_str = info.get('year')
            try:
                candidate['year'] = int(year_str) if year_str else None
            except (TypeError, ValueError):
                candidate['year'] = None
            scored_candidates.append((sim, candidate))

        from refchecker.core.identity_resolver import IdentityResolver
        resolver = IdentityResolver()
        cited_for_resolver = {
            'title': title,
            'year': reference.get('year'),
            'authors': ref_authors,
            'venue': reference.get('venue') or reference.get('journal'),
        }
        resolved = resolver.resolve(cited_for_resolver, scored_candidates)
        if resolved is None:
            logger.debug(
                f'DBLP: no candidate passed identity resolver for "{title}"'
            )
            return None, [], None

        best_hit, decision = resolved
        best_score = decision.score
        # DBLP's secondary precision floor — keep alongside the resolver so a
        # weakly-similar accept (e.g. title floor 0.70) still requires DBLP-
        # grade word overlap before reporting a verified match.
        if best_score < 0.85:
            logger.debug(
                f'DBLP: resolver accepted but score {best_score:.2f} below '
                f'DBLP precision floor for "{title}"'
            )
            return None, [], None

        # Pull the author names back out for downstream construction.
        hit_author_names = best_hit.get('authors', []) or []

        # Build verified_data in the standard format
        hit_url = best_hit.get('url', '')
        hit_year = best_hit.get('year', '')

        verified_data = {
            'title': best_hit.get('title', ''),
            'authors': hit_author_names,
            'year': int(hit_year) if str(hit_year).isdigit() else None,
            'venue': best_hit.get('venue', ''),
            'url': hit_url,
            '_matched_database': 'DBLP',
            'source': 'dblp',
        }

        # Validate year
        errors: List[Dict[str, Any]] = []
        cited_year = reference.get('year')
        if cited_year and hit_year:
            try:
                if int(cited_year) != int(hit_year):
                    errors.append({
                        'warning_type': 'year',
                        'warning_details': f'Year mismatch: cited {cited_year}, DBLP has {hit_year}',
                        'ref_year_correct': int(hit_year),
                    })
            except (ValueError, TypeError):
                pass

        logger.debug(f'DBLP: verified "{title}" (score={best_score:.2f}, url={hit_url})')
        return verified_data, errors, hit_url
