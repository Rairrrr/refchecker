#!/usr/bin/env python3
"""Chinese Academic Reference Checker.

This checker handles Chinese-language references (CSCD core journals, Chinese
conference papers, Chinese journal articles) that fall through the cracks of
Semantic Scholar / DBLP / ACL Anthology. It is **not** intended to verify
English-language references — those should continue to be handled by the
existing fallback chain.

Strategy
--------
1. **Heuristic gate**: We only attempt verification when the reference looks
   Chinese (CJK characters in the title, author list, or venue, or a known
   Chinese venue keyword). For non-Chinese inputs we return ``(None, [], None)``
   immediately and let the regular pipeline continue.
2. **Primary source — OpenAlex** with explicit ``language:zh`` filtering.
   OpenAlex is free, requires no API key, has a polite-pool ``mailto``
   convention, and is reachable from inside China. Its Chinese coverage is
   imperfect (recent studies put declared-Chinese works at ~5% of the index,
   with significant misclassification), but it is the best free option that
   actually works without requiring scraping behind the GFW.
3. **Secondary cross-check — CrossRef**. A growing fraction of CSCD core
   Chinese journals register DOIs through CrossRef (often under prefixes such
   as ``10.7544/`` for *计算机研究与发展*, ``10.11897/`` for *计算机学报*,
   etc.). When OpenAlex misses, we fall back to a CrossRef bibliographic query.

Both upstreams are accessed via the official public endpoints — no scraping,
no blocked-domain dependencies, no auth required.

Why not AMiner, CNKI, Wanfang, Baidu Scholar?
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* **AMiner**: the open API now requires an API key obtained via Tsinghua's
  console; the free quota is tight and the workflow is not deployment-ready.
* **CNKI / Wanfang**: no free public API; the available "APIs" require paid
  institutional contracts. Scraping is fragile and ToS-hostile.
* **Baidu Scholar**: HTML-only, frequent UI changes, anti-scraping defenses.

If a project later gains an AMiner API key, this module can be extended with a
third backend without touching the contract.

Contract
--------
Implements the same ``verify_reference`` shape as the other checkers in this
package so it can be slotted into ``EnhancedHybridReferenceChecker`` as another
fallback API (see ``cn_papers_WIRING.md``).
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from refchecker.utils.error_utils import format_year_mismatch
from refchecker.utils.text_utils import (
    clean_title_for_search,
    compare_authors,
    find_best_match,
)

logger = logging.getLogger(__name__)


# CJK Unicode ranges:
#   CJK Unified Ideographs:           U+4E00 – U+9FFF
#   CJK Unified Ideographs Ext A:     U+3400 – U+4DBF
#   CJK Compatibility Ideographs:     U+F900 – U+FAFF
#   Hiragana / Katakana are excluded so we don't false-positive on Japanese
#   references (they should not be verified by this checker).
_CJK_RE = re.compile(r"[㐀-䶿一-鿿豈-﫿]")

# Known Chinese-venue keywords. These are romanized fragments commonly seen in
# bibliographies that may not contain CJK characters but clearly refer to
# Chinese-published work.
_CHINESE_VENUE_KEYWORDS = (
    "zhongguo",            # 中国
    "xuebao",              # 学报
    "yanjiu yu fazhan",    # 研究与发展
    "ruan jian xue bao",   # 软件学报 (romanized variant)
    "jisuanji",            # 计算机
    "kexue tongbao",       # 科学通报
    "zhonghua",            # 中华
    "chinese journal",
    "journal of computer research and development",
    "chinese journal of computers",
    "journal of software (china)",
)

# CSCD / Chinese core journal DOI prefixes worth biasing toward in CrossRef.
# This list is small and conservative — adding more is a one-line change.
_CN_DOI_PREFIXES = (
    "10.7544",   # 计算机研究与发展 (Journal of Computer Research and Development)
    "10.11897",  # 计算机学报 (Chinese Journal of Computers)
    "10.13328",  # 软件学报 (Journal of Software)
    "10.16383",  # 中国科学
    "10.1360",   # SCIENCE CHINA series (some are bilingual)
)


def _contains_cjk(text: str) -> bool:
    """Return True iff *text* contains at least one CJK ideograph."""

    if not text:
        return False
    return bool(_CJK_RE.search(text))


def is_chinese_reference(reference: Dict[str, Any]) -> bool:
    """Heuristic: does this reference plausibly point to a Chinese-language work?

    Triggers (any one is sufficient):
        * Title contains CJK characters
        * Any author name contains CJK characters
        * Venue / journal contains CJK characters
        * Venue string matches a known Chinese-venue romanization
        * raw_text contains CJK characters (catches cases where the title was
          stripped during parsing but the original line still has Chinese)
    """

    if not isinstance(reference, dict):
        return False

    title = reference.get("title") or ""
    venue = reference.get("venue") or reference.get("journal") or ""
    raw_text = reference.get("raw_text") or ""

    if _contains_cjk(title) or _contains_cjk(venue) or _contains_cjk(raw_text):
        return True

    authors = reference.get("authors") or []
    for author in authors:
        if isinstance(author, str) and _contains_cjk(author):
            return True
        if isinstance(author, dict):
            name = author.get("name") or author.get("display_name") or ""
            if _contains_cjk(name):
                return True

    venue_lower = venue.lower()
    for needle in _CHINESE_VENUE_KEYWORDS:
        if needle in venue_lower:
            return True

    return False


class ChineseAcademicChecker:
    """Verify Chinese-language references via OpenAlex + CrossRef.

    Parameters
    ----------
    email:
        Email for OpenAlex / CrossRef polite-pool access. Optional but
        recommended for stable rate limits.
    api_key:
        Currently unused (reserved for a future AMiner backend). Accepted in
        ``__init__`` so the call site in ``enhanced_hybrid_checker`` can pass
        ``os.environ.get("AMINER_API_KEY")`` without breaking.
    request_timeout:
        Per-request HTTP timeout in seconds.
    max_retries:
        Number of times to retry a transient network failure with exponential
        backoff.
    """

    def __init__(
        self,
        email: Optional[str] = None,
        api_key: Optional[str] = None,
        request_timeout: int = 20,
        max_retries: int = 3,
    ) -> None:
        self.email = email
        self.api_key = api_key  # reserved for AMiner extension
        self.request_timeout = request_timeout
        self.max_retries = max_retries
        self.request_delay = 0.1
        self.backoff_factor = 2
        self.cache_dir: Optional[str] = None

        ua = "RefChecker/1.0.0 ChineseAcademicChecker"
        if email:
            ua += f" mailto:{email}"
        self.headers = {
            "Accept": "application/json",
            # Charset hint helps some servers return UTF-8 instead of guessing.
            "Accept-Charset": "utf-8",
            "User-Agent": ua,
        }

        self.openalex_base = "https://api.openalex.org"
        self.crossref_base = "https://api.crossref.org"

    # ------------------------------------------------------------------ utils

    def _http_get_json(
        self, url: str, params: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """GET *url* with retry/backoff. Returns parsed JSON, or None on failure.

        Encoding: we explicitly read bytes and decode as UTF-8 so that Chinese
        characters always round-trip correctly regardless of the ambient
        PYTHONIOENCODING value or the server's stated charset.
        """

        last_err: Optional[BaseException] = None
        for attempt in range(self.max_retries):
            try:
                time.sleep(self.request_delay)
                response = requests.get(
                    url,
                    headers=self.headers,
                    params=params,
                    timeout=self.request_timeout,
                )

                if response.status_code == 429:
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        try:
                            wait_time = int(retry_after) + 1
                        except ValueError:
                            wait_time = (
                                self.request_delay
                                * (self.backoff_factor ** attempt)
                                + 1
                            )
                    else:
                        wait_time = (
                            self.request_delay
                            * (self.backoff_factor ** attempt)
                            + 1
                        )
                    logger.debug(
                        "ChineseAcademicChecker: 429 from %s, sleeping %.2fs",
                        url,
                        wait_time,
                    )
                    time.sleep(wait_time)
                    continue

                if response.status_code == 404:
                    return None

                response.raise_for_status()

                # Force UTF-8 regardless of what the server claims so CJK
                # characters survive round-trip on Windows shells.
                response.encoding = "utf-8"
                return response.json()

            except requests.exceptions.RequestException as exc:
                last_err = exc
                wait_time = (
                    self.request_delay * (self.backoff_factor ** attempt) + 1
                )
                logger.debug(
                    "ChineseAcademicChecker: request to %s failed (%s); "
                    "retry in %.2fs",
                    url,
                    exc,
                    wait_time,
                )
                time.sleep(wait_time)

        logger.warning(
            "ChineseAcademicChecker: all %d retries failed for %s (last error: %s)",
            self.max_retries,
            url,
            last_err,
        )
        return None

    # ----------------------------------------------------------- OpenAlex API

    def _openalex_search(
        self, query: str, year: Optional[int], limit: int = 5
    ) -> List[Dict[str, Any]]:
        """Search OpenAlex restricted to Chinese-language works."""

        params: Dict[str, Any] = {
            "search": query,
            "per_page": min(limit, 25),
            # Restrict to Chinese so we don't spuriously match an English paper
            # that happens to share keywords with our query.
            "filter": "language:zh",
            "select": (
                "id,doi,title,display_name,publication_year,authorships,"
                "type,language,primary_location,locations,ids,open_access"
            ),
        }
        if year:
            # Combine with the language filter (OpenAlex uses comma-separated
            # filter values).
            params["filter"] = f"language:zh,publication_year:{year}"
        if self.email:
            params["mailto"] = self.email

        data = self._http_get_json(f"{self.openalex_base}/works", params)
        if not data:
            return []
        return data.get("results", []) or []

    @staticmethod
    def _openalex_author_names(work: Dict[str, Any]) -> List[str]:
        names: List[str] = []
        for authorship in work.get("authorships") or []:
            author = authorship.get("author") or {}
            name = author.get("display_name")
            if name:
                names.append(name)
        return names

    @staticmethod
    def _openalex_url(work: Dict[str, Any]) -> Optional[str]:
        open_access = work.get("open_access") or {}
        if open_access.get("is_oa") and open_access.get("oa_url"):
            return open_access["oa_url"]

        primary = work.get("primary_location") or {}
        if primary.get("landing_page_url"):
            return primary["landing_page_url"]

        doi = work.get("doi")
        if doi:
            from refchecker.utils.doi_utils import construct_doi_url

            return construct_doi_url(doi)

        ids = work.get("ids") or {}
        if ids.get("doi"):
            from refchecker.utils.doi_utils import construct_doi_url

            return construct_doi_url(ids["doi"])

        return work.get("id")  # OpenAlex canonical URL is the id field

    # ------------------------------------------------------------ CrossRef API

    def _crossref_search(
        self, query: str, year: Optional[int], limit: int = 5
    ) -> List[Dict[str, Any]]:
        """Search CrossRef using bibliographic query.

        CrossRef does not filter on language, but Chinese-registered DOIs
        (especially CSCD-core journals) often appear here when OpenAlex misses.
        """

        params: Dict[str, Any] = {
            "query.bibliographic": query,
            "rows": min(limit, 20),
            "select": (
                "DOI,title,author,published,publisher,container-title,type,URL"
            ),
        }
        if year:
            params["filter"] = (
                f"from-pub-date:{year},until-pub-date:{year}"
            )
        if self.email:
            params["mailto"] = self.email

        data = self._http_get_json(f"{self.crossref_base}/works", params)
        if not data:
            return []
        return (data.get("message") or {}).get("items") or []

    @staticmethod
    def _crossref_author_names(work: Dict[str, Any]) -> List[str]:
        names: List[str] = []
        for author in work.get("author") or []:
            if not isinstance(author, dict):
                continue
            name = author.get("name")
            if not name:
                given = author.get("given") or ""
                family = author.get("family") or ""
                name = f"{given} {family}".strip()
            if name:
                names.append(name)
        return names

    @staticmethod
    def _crossref_year(work: Dict[str, Any]) -> Optional[int]:
        published = work.get("published") or work.get("issued") or {}
        date_parts = published.get("date-parts") or []
        if date_parts and date_parts[0]:
            try:
                return int(date_parts[0][0])
            except (TypeError, ValueError, IndexError):
                return None
        return None

    @staticmethod
    def _crossref_url(work: Dict[str, Any]) -> Optional[str]:
        if work.get("URL"):
            return work["URL"]
        doi = work.get("DOI")
        if doi:
            from refchecker.utils.doi_utils import construct_doi_url

            return construct_doi_url(doi)
        return None

    @staticmethod
    def _crossref_doi_looks_chinese(doi: Optional[str]) -> bool:
        if not doi:
            return False
        for prefix in _CN_DOI_PREFIXES:
            if doi.startswith(prefix + "/") or doi.startswith(prefix + "."):
                return True
        return False

    # ---------------------------------------------------- normalised matching

    @staticmethod
    def _normalised_for_match(work: Dict[str, Any]) -> Dict[str, Any]:
        """Map an upstream record into the shape find_best_match expects."""

        title = work.get("display_name") or work.get("title")
        if isinstance(title, list):
            title = title[0] if title else ""
        year = (
            work.get("publication_year")
            or ChineseAcademicChecker._crossref_year(work)
        )
        return {**work, "title": title or "", "publication_year": year}

    # ---------------------------------------------------------- main contract

    def verify_reference(
        self, reference: Dict[str, Any]
    ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
        """Verify a Chinese reference.

        Returns
        -------
        ``(verified_data, errors, url)`` matching the checker contract used by
        the other refchecker fallback APIs. When the reference does not look
        Chinese, or when no upstream returns a match, all three are ``None`` /
        empty.
        """

        if not is_chinese_reference(reference):
            logger.debug(
                "ChineseAcademicChecker: reference does not look Chinese; "
                "skipping"
            )
            return None, [], None

        title = (reference.get("title") or "").strip()
        authors = reference.get("authors") or []
        year = reference.get("year") or 0
        try:
            year_int: Optional[int] = int(year) if year else None
        except (TypeError, ValueError):
            year_int = None

        if not title:
            logger.debug(
                "ChineseAcademicChecker: no title to search on; skipping"
            )
            return None, [], None

        cleaned_title = clean_title_for_search(title) or title

        # ----- Backend 1: OpenAlex (language:zh) --------------------------
        try:
            oa_hits = self._openalex_search(cleaned_title, year_int)
        except Exception as exc:  # noqa: BLE001 — never let a backend crash callers
            logger.warning(
                "ChineseAcademicChecker: OpenAlex search raised %s", exc
            )
            oa_hits = []

        oa_processed = [self._normalised_for_match(w) for w in oa_hits]
        oa_match, oa_score = (
            find_best_match(oa_processed, cleaned_title, year_int, authors)
            if oa_processed
            else (None, 0.0)
        )

        # ----- Backend 2: CrossRef (always tried — cheap, complementary) --
        try:
            cr_hits = self._crossref_search(cleaned_title, year_int)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "ChineseAcademicChecker: CrossRef search raised %s", exc
            )
            cr_hits = []

        # CrossRef returns titles as a list; flatten and prefer items whose DOI
        # looks Chinese (CSCD-core prefix) when scoring ties.
        cr_processed: List[Dict[str, Any]] = []
        for item in cr_hits:
            normalised = self._normalised_for_match(item)
            cr_processed.append(normalised)

        cr_match, cr_score = (
            find_best_match(cr_processed, cleaned_title, year_int, authors)
            if cr_processed
            else (None, 0.0)
        )

        # Bonus for CrossRef hits with Chinese-prefix DOIs — gives CSCD-core
        # journal records a slight edge over generic CrossRef noise.
        if cr_match and self._crossref_doi_looks_chinese(cr_match.get("DOI")):
            cr_score = min(1.0, cr_score + 0.05)

        # ----- Choose the better hit --------------------------------------
        chosen: Optional[Dict[str, Any]] = None
        chosen_source = ""
        if oa_match and oa_score >= cr_score and oa_score >= 0.6:
            chosen = oa_match
            chosen_source = "openalex"
        elif cr_match and cr_score >= 0.6:
            chosen = cr_match
            chosen_source = "crossref"

        if not chosen:
            logger.debug(
                "ChineseAcademicChecker: no acceptable match "
                "(openalex_score=%.2f, crossref_score=%.2f) for title='%s'",
                oa_score,
                cr_score,
                cleaned_title[:80],
            )
            return None, [], None

        errors: List[Dict[str, Any]] = []

        if chosen_source == "openalex":
            upstream_authors = self._openalex_author_names(chosen)
            upstream_year = chosen.get("publication_year")
            url = self._openalex_url(chosen)
        else:
            upstream_authors = self._crossref_author_names(chosen)
            upstream_year = self._crossref_year(chosen)
            url = self._crossref_url(chosen)

        # Author mismatch detection. We re-use the shared compare_authors
        # utility, which already handles transliterated CJK names reasonably.
        if authors and upstream_authors:
            authors_match, author_error = compare_authors(
                authors,
                [{"name": n} for n in upstream_authors],
            )
            if not authors_match:
                errors.append(
                    {
                        "error_type": "author",
                        "error_details": author_error,
                        "ref_authors_correct": ", ".join(upstream_authors),
                    }
                )

        # Year mismatch is reported as a warning, matching the convention in
        # the OpenAlex / CrossRef checkers.
        if year_int and upstream_year and year_int != upstream_year:
            errors.append(
                {
                    "warning_type": "year",
                    "warning_details": format_year_mismatch(
                        year_int, upstream_year
                    ),
                    "ref_year_correct": upstream_year,
                }
            )

        logger.debug(
            "ChineseAcademicChecker: verified via %s (score=%.2f) -> %s",
            chosen_source,
            max(oa_score, cr_score),
            url,
        )

        return chosen, errors, url


if __name__ == "__main__":
    # Smoke test (network required).
    import json

    logging.basicConfig(level=logging.DEBUG)
    checker = ChineseAcademicChecker(email="test@example.com")
    sample = {
        "title": "深度学习模型可解释性研究综述",
        "authors": ["化盈盈"],
        "year": 2020,
        "venue": "计算机研究与发展",
        "raw_text": "化盈盈. 深度学习模型可解释性研究综述. 计算机研究与发展, 2020.",
    }
    verified, errs, url = checker.verify_reference(sample)
    print(json.dumps({"found": bool(verified), "errors": errs, "url": url},
                     ensure_ascii=False, indent=2))
