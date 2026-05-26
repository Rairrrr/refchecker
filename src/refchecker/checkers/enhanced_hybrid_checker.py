#!/usr/bin/env python3
"""
Enhanced Hybrid Reference Checker with Multiple API Sources

This module provides an improved hybrid reference checker that intelligently combines
multiple API sources for optimal reliability and performance. It replaces Google Scholar
with more reliable alternatives while maintaining backward compatibility.

New API Integration Priority:
1. Local Semantic Scholar Database (fastest, offline)
2. Semantic Scholar API (reliable, good coverage)  
3. OpenAlex API (excellent reliability, replaces Google Scholar)
4. CrossRef API (best for DOI-based verification)
5. Google Scholar (final fallback, kept for legacy support)

Usage:
    from enhanced_hybrid_checker import EnhancedHybridReferenceChecker
    
    checker = EnhancedHybridReferenceChecker(
        semantic_scholar_api_key="your_key",
        db_path="path/to/db.sqlite",
        contact_email="your@email.com"
    )
    
    verified_data, errors, url = checker.verify_reference(reference)
"""

import logging
import random
import re
import requests
import threading
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed
from importlib import import_module
from typing import Dict, List, Tuple, Optional, Any

from refchecker.utils.database_config import DATABASE_LABELS, DATABASE_LOOKUP_ORDER

logger = logging.getLogger(__name__)

class EnhancedHybridReferenceChecker:
    """
    Enhanced hybrid reference checker with multiple API sources for improved reliability
    """

    def _initialize_checker(self, module_name: str, class_name: str, log_name: str,
                            *args: Any, error_level: str = 'warning', **kwargs: Any) -> Any:
        """Initialize an optional checker and keep logging behavior consistent."""
        try:
            module = import_module(f'.{module_name}', package=__package__)
            checker_class = getattr(module, class_name)
            checker = checker_class(*args, **kwargs)
            logger.debug(f"Enhanced Hybrid: {log_name} initialized")
            return checker
        except Exception as exc:
            log_message = f"Enhanced Hybrid: Failed to initialize {log_name}: {exc}"
            if error_level == 'error':
                logger.error(log_message)
            else:
                logger.warning(log_message)
            return None
    
    def __init__(self, semantic_scholar_api_key: Optional[str] = None,
                 db_path: Optional[str] = None,
                 db_paths: Optional[Dict[str, str]] = None,
                 contact_email: Optional[str] = None,
                 enable_openalex: bool = True,
                 enable_crossref: bool = True,
                 enable_arxiv_citation: bool = True,
                 enable_acl_anthology: bool = True,
                 enable_cn_papers: bool = True,
                 debug_mode: bool = False,
                 cache_dir: Optional[str] = None):
        """
        Initialize the enhanced hybrid reference checker
        
        Args:
            semantic_scholar_api_key: Optional API key for Semantic Scholar
            db_path: Optional path to local Semantic Scholar database
            contact_email: Email for polite pool access to APIs
            enable_openalex: Whether to use OpenAlex API
            enable_crossref: Whether to use CrossRef API
            enable_arxiv_citation: Whether to use ArXiv Citation checker as authoritative source
            enable_acl_anthology: Whether to use ACL Anthology API
            enable_cn_papers: Whether to use Chinese Academic checker (OpenAlex zh + CrossRef)
            debug_mode: Whether to enable debug logging
        """
        self.contact_email = contact_email
        self.debug_mode = debug_mode
        
        # Initialize ArXiv Citation checker (authoritative source for ArXiv papers)
        self.arxiv_citation = None
        if enable_arxiv_citation:
            self.arxiv_citation = self._initialize_checker(
                'arxiv_citation', 'ArXivCitationChecker', 'ArXiv Citation checker'
            )
        
        # Initialize local database checkers (S2 first, then optional additional DBs)
        resolved_db_paths = dict(db_paths or {})
        if db_path and 's2' not in resolved_db_paths:
            resolved_db_paths['s2'] = db_path
        self.db_paths = resolved_db_paths

        self.local_db = None  # Backward-compat alias for S2 local DB
        self.local_db_checkers: List[Tuple[str, str, Any]] = []
        for db_name in DATABASE_LOOKUP_ORDER:
            db_file = resolved_db_paths.get(db_name)
            if not db_file:
                continue
            checker_key = f'local_{db_name}'
            checker_label = DATABASE_LABELS.get(db_name, db_name.upper())
            checker = self._initialize_checker(
                'local_semantic_scholar',
                'LocalNonArxivReferenceChecker',
                f'local {checker_label} database',
                db_path=db_file,
                database_label=checker_label,
                database_key=checker_key,
                error_level='error',
            )
            if checker is None:
                raise RuntimeError(
                    f"Failed to open local {checker_label} database at {db_file}. "
                    f"Check that the file exists and contains a valid 'papers' table."
                )
            self.local_db_checkers.append((checker_key, checker_label, checker))
            if db_name == 's2':
                self.local_db = checker
            logger.debug(f"Enhanced Hybrid: Local {checker_label} database enabled at {db_file}")
        
        # Initialize Semantic Scholar API
        self.semantic_scholar = self._initialize_checker(
            'semantic_scholar', 'NonArxivReferenceChecker', 'Semantic Scholar API',
            api_key=semantic_scholar_api_key, error_level='error'
        )
        
        # Initialize OpenAlex API
        self.openalex = None
        if enable_openalex:
            self.openalex = self._initialize_checker(
                'openalex', 'OpenAlexReferenceChecker', 'OpenAlex API', email=contact_email
            )
        
        # Initialize CrossRef API
        self.crossref = None
        if enable_crossref:
            self.crossref = self._initialize_checker(
                'crossref', 'CrossRefReferenceChecker', 'CrossRef API', email=contact_email
            )
        
        # Initialize OpenReview checker
        self.openreview = self._initialize_checker(
            'openreview_checker', 'OpenReviewReferenceChecker', 'OpenReview checker'
        )
        
        # Initialize DBLP checker (curated CS bibliography, strong for conferences)
        self.dblp = self._initialize_checker(
            'dblp', 'DBLPReferenceChecker', 'DBLP checker', email=contact_email
        )
        
        # Initialize ACL Anthology checker (NLP/CL bibliography)
        self.acl_anthology = None
        if enable_acl_anthology:
            self.acl_anthology = self._initialize_checker(
                'acl_anthology', 'ACLAnthologyReferenceChecker', 'ACL Anthology checker',
                email=contact_email
            )

        # Initialize Chinese Academic checker (CSCD/CSSCI core Chinese journals
        # via OpenAlex language:zh + CrossRef DOI cross-check). Cheap to leave
        # on by default — short-circuits to None for non-Chinese references.
        self.cn_papers = None
        if enable_cn_papers:
            self.cn_papers = self._initialize_checker(
                'cn_papers', 'ChineseAcademicChecker', 'Chinese Academic checker',
                email=contact_email
            )

        # Google Scholar removed - using more reliable APIs only

        # Propagate cache_dir to all sub-checkers for API response caching
        self.cache_dir = cache_dir
        all_local_checkers = [checker for _, _, checker in self.local_db_checkers]
        for checker in (self.arxiv_citation, *all_local_checkers, self.semantic_scholar,
                        self.openalex, self.crossref, self.openreview, self.dblp,
                        self.acl_anthology, self.cn_papers):
            if checker is not None:
                checker.cache_dir = cache_dir

        # Track API performance for adaptive selection
        self.api_stats = {
            'arxiv_citation': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
            'semantic_scholar': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
            'openalex': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
            'crossref': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
            'openreview': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
            'dblp': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
            'acl_anthology': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
            'cn_papers': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
        }
        for checker_key, _, _ in self.local_db_checkers:
            self.api_stats.setdefault(
                checker_key,
                {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
            )
        
        # Track failed API calls for retry logic - OPTIMIZED CONFIGURATION
        self.retry_base_delay = 1  # Base delay for retrying throttled APIs (seconds)
        self.retry_backoff_factor = 1.5  # Exponential backoff multiplier
        self.max_retry_delay = 20  # Maximum delay cap in seconds
        
        # Per-API concurrency semaphores for bulk mode.
        # Each API independently limits its own concurrent calls, so a 429
        # backoff on one API doesn't block calls to other APIs.
        # local_db has no limit (instant), ArXiv is rate-limited to 1 (3s gap),
        # others allow moderate parallelism.
        self._api_semaphores: Dict[str, threading.Semaphore] = {
            'arxiv_citation': threading.Semaphore(2),   # ArXiv has 3s rate gap
            'semantic_scholar': threading.Semaphore(3),  # moderate parallelism
            'crossref': threading.Semaphore(3),
            'openalex': threading.Semaphore(3),
            'dblp': threading.Semaphore(2),
            'openreview': threading.Semaphore(2),
            'acl_anthology': threading.Semaphore(2),
            'cn_papers': threading.Semaphore(2),  # fans out to 2 upstreams per call
        }
        for checker_key, _, _ in self.local_db_checkers:
            self._api_semaphores.setdefault(checker_key, threading.Semaphore(100))

        # Cumulative timing accumulators (wall-clock seconds per API, thread-safe)
        self._api_total_time: Dict[str, float] = {k: 0.0 for k in self.api_stats}
        self._api_sem_wait_time: Dict[str, float] = {k: 0.0 for k in self.api_stats}
        self._api_retry_sleep_time: float = 0.0
        self._api_time_lock = threading.Lock()

        # Orchestrator-level observability counters (lock-guarded by
        # `_api_time_lock` — tiny critical sections, no need for a separate lock).
        #
        # `_fanout_cancelled_count` increments by 1 **per orchestration call
        # that early-returned** (i.e. the loop decided it had enough and
        # didn't wait on the remaining futures). The previous semantics
        # counted ``Future.cancel()`` *successes*, but Python returns False
        # from ``cancel()`` on any future that has already started executing
        # — which in practice is every future in a typical race. That made
        # the counter stuck at 0 even when early-exit was actually firing
        # (e.g. I9 in ``_verify_arxiv_parallel``). Counting early-return
        # events directly is the metric that actually answers "did the
        # parallel design save time on this workload?".
        #
        # `_identity_rejected_count` increments every time the IdentityResolver
        # gate rejects a complete-data candidate inside the fan-out loop —
        # measures wrong-paper risk caught by the gate.
        self._fanout_cancelled_count: int = 0
        self._identity_rejected_count: int = 0
    
    def _update_api_stats(self, api_name: str, success: bool, duration: float):
        """Update API performance statistics"""
        if api_name in self.api_stats:
            stats = self.api_stats[api_name]
            if success:
                stats['success'] += 1
            else:
                stats['failure'] += 1
            
            # Update average time (simple moving average)
            total_calls = stats['success'] + stats['failure']
            stats['avg_time'] = ((stats['avg_time'] * (total_calls - 1)) + duration) / total_calls

    @staticmethod
    def _append_attempted_api(attempted_apis: List[str], api_name: str) -> None:
        """Track unique checker attempts in first-seen order."""
        if api_name and api_name not in attempted_apis:
            attempted_apis.append(api_name)

    def _format_api_name(self, api_name: str) -> str:
        """Convert internal checker names into user-facing labels."""
        if api_name.startswith('local_'):
            local_key = api_name.replace('local_', '')
            label = DATABASE_LABELS.get(local_key)
            if label:
                return f'local {label} DB'
        return {
            'arxiv_citation': 'ArXiv',
            'semantic_scholar': 'Semantic Scholar',
            'openalex': 'OpenAlex',
            'crossref': 'CrossRef',
            'dblp': 'DBLP',
            'openreview': 'OpenReview',
            'acl_anthology': 'ACL Anthology',
            'cn_papers': 'Chinese Academic',
        }.get(api_name, api_name.replace('_', ' '))

    def _annotate_match_source(
        self,
        verified_data: Optional[Dict[str, Any]],
        api_name: str,
        api_instance: Any,
    ) -> Optional[Dict[str, Any]]:
        """Attach the matched checker/database to the verified payload."""
        if not isinstance(verified_data, dict):
            return verified_data
        local_label = getattr(api_instance, 'database_label', None)
        if not isinstance(local_label, str) or not local_label.strip():
            local_label = None
        matched_label = local_label or self._format_api_name(api_name)
        verified_data.setdefault('_matched_checker', api_name)
        verified_data.setdefault('_matched_database', matched_label)
        return verified_data

    def _iter_local_db_checkers(self) -> List[Tuple[str, str, Any]]:
        """Return configured local DB checkers, honoring legacy test setup."""
        # TODO: remove legacy `self.local_db` fallback after dependent tests are
        # fully migrated to assert against `local_db_checkers`.
        if self.local_db_checkers:
            return self.local_db_checkers
        if self.local_db is not None:
            return [('local_s2', 'Semantic Scholar', self.local_db)]
        return []

    def _format_failure_detail(self, api_name: str, failure_type: str,
                               detail: Optional[str] = None) -> str:
        """Create a short, specific checker failure description."""
        api_label = self._format_api_name(api_name)
        cleaned_detail = ' '.join(str(detail).split()) if detail else ''
        if cleaned_detail:
            if cleaned_detail.lower().startswith(api_label.lower()):
                return cleaned_detail
            return f'{api_label}: {cleaned_detail}'

        fallback_details = {
            'timeout': f'{api_label}: request timed out',
            'throttled': f'{api_label}: rate limited or temporarily unavailable',
            'server_error': f'{api_label}: server error',
            'other': f'{api_label}: unexpected checker error',
        }
        return fallback_details.get(failure_type, f'{api_label}: verification failed')

    def _build_unverified_error_details(self, attempted_apis: List[str],
                                        failed_apis: List[Dict[str, Any]]) -> str:
        """Summarize which checkers returned no match versus which failed."""
        failed_api_names = {failed_api['name'] for failed_api in failed_apis}
        negative_attempts = [
            self._format_api_name(api_name)
            for api_name in attempted_apis
            if api_name not in failed_api_names
        ]
        failure_details = [
            failed_api.get('failure_detail') or self._format_failure_detail(
                failed_api['name'],
                failed_api.get('failure_type', 'other'),
            )
            for failed_api in failed_apis
        ]

        if negative_attempts and failure_details:
            return (
                f"Paper not found by any checker; no match in {', '.join(negative_attempts)}; "
                f"checker failures: {'; '.join(failure_details)}"
            )
        if negative_attempts:
            return f"Paper not found by any checker; no match in {', '.join(negative_attempts)}"
        if failure_details:
            return f"All available checkers failed: {'; '.join(failure_details)}"
        return 'Paper not found by any checker'
    
    def _try_api(self, api_name: str, api_instance: Any, reference: Dict[str, Any], is_retry: bool = False) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str], bool, str, str]:
        """
        Try to verify reference with a specific API and track performance.
        
        Uses per-API semaphores so different APIs don't block each other.
        A 429 backoff on Semantic Scholar won't prevent ArXiv or DB lookups.
        
        Returns:
            Tuple of (verified_data, errors, url, success, failure_type, failure_detail)
            failure_type can be: 'none', 'not_found', 'throttled', 'timeout', 'other'
        """
        if not api_instance:
            return None, [], None, False, 'none', ''
        
        # Acquire per-API semaphore (limits concurrent calls to this specific API)
        sem = self._api_semaphores.get(api_name)
        sem_wait_start = time.time()
        if sem is not None:
            sem.acquire()
        sem_wait = time.time() - sem_wait_start
        
        start_time = time.time()
        failure_type = 'none'
        
        try:
            verified_data, errors, url = api_instance.verify_reference(reference)
            duration = time.time() - start_time
            
            # Check if we got API failure errors indicating retryable failure
            api_failure_errors = [err for err in errors if err.get('error_type') == 'api_failure']
            if api_failure_errors:
                # This is a retryable API failure, not a verification result
                self._update_api_stats(api_name, False, duration)
                api_failure_detail = api_failure_errors[0].get('error_details', 'temporary API failure')
                logger.debug(f"Enhanced Hybrid: {api_name} API failed in {duration:.2f}s: {api_failure_detail}")
                return None, [], None, False, 'throttled', self._format_failure_detail(
                    api_name,
                    'throttled',
                    api_failure_detail,
                )  # Treat API failures as throttling for retry logic
            
            # Consider it successful if we found data or verification errors (i.e., we could verify something)
            success = verified_data is not None or len(errors) > 0
            self._update_api_stats(api_name, success, duration)
            
            if success:
                verified_data = self._annotate_match_source(verified_data, api_name, api_instance)
                retry_info = " (retry)" if is_retry else ""
                logger.debug(f"Enhanced Hybrid: {api_name} successful in {duration:.2f}s{retry_info}, URL: {url}")
                return verified_data, errors, url, True, 'none', ''
            else:
                logger.debug(f"Enhanced Hybrid: {api_name} found no results in {duration:.2f}s")
                return None, [], None, False, 'not_found', ''
                
        except requests.exceptions.Timeout as e:
            duration = time.time() - start_time
            self._update_api_stats(api_name, False, duration)
            failure_type = 'timeout'
            logger.debug(f"Enhanced Hybrid: {api_name} timed out in {duration:.2f}s: {e}")
            return None, [], None, False, failure_type, self._format_failure_detail(
                api_name,
                failure_type,
                str(e) or None,
            )
            
        except requests.exceptions.RequestException as e:
            duration = time.time() - start_time
            self._update_api_stats(api_name, False, duration)
            
            # Check if it's a rate limiting or server error that should be retried
            error_str = str(e).lower()
            status_code = getattr(e.response, 'status_code', None) if hasattr(e, 'response') and e.response else None
            
            if (status_code == 429) or "429" in str(e) or "rate limit" in error_str:
                failure_type = 'throttled'
                self.api_stats[api_name]['throttled'] += 1
                logger.debug(f"Enhanced Hybrid: {api_name} rate limited in {duration:.2f}s: {e}")
            elif (status_code and status_code >= 500) or "500" in str(e) or "502" in str(e) or "503" in str(e) or "server error" in error_str or "service unavailable" in error_str:
                failure_type = 'server_error'
                logger.debug(f"Enhanced Hybrid: {api_name} server error in {duration:.2f}s: {e}")
            else:
                failure_type = 'other'
                logger.debug(f"Enhanced Hybrid: {api_name} failed in {duration:.2f}s: {e}")

            failure_detail = str(e).strip()
            if status_code and str(status_code) not in failure_detail:
                failure_detail = f'HTTP {status_code}: {failure_detail}' if failure_detail else f'HTTP {status_code}'
            return None, [], None, False, failure_type, self._format_failure_detail(
                api_name,
                failure_type,
                failure_detail or None,
            )
            
        except Exception as e:
            duration = time.time() - start_time
            self._update_api_stats(api_name, False, duration)
            failure_type = 'other'
            logger.debug(f"Enhanced Hybrid: {api_name} failed in {duration:.2f}s: {e}")
            return None, [], None, False, failure_type, self._format_failure_detail(
                api_name,
                failure_type,
                str(e) or None,
            )
        finally:
            # Accumulate timing stats
            call_duration = time.time() - start_time
            with self._api_time_lock:
                self._api_total_time[api_name] = self._api_total_time.get(api_name, 0) + call_duration
                self._api_sem_wait_time[api_name] = self._api_sem_wait_time.get(api_name, 0) + sem_wait
            # Release per-API semaphore so other refs can use this API
            if sem is not None:
                sem.release()

    def _is_data_complete(self, verified_data: Dict[str, Any], reference: Dict[str, Any]) -> bool:
        """
        Check if the verified data is sufficiently complete for the reference verification
        
        Args:
            verified_data: Paper data returned by API
            reference: Original reference data
            
        Returns:
            True if data is complete enough to use, False if incomplete
        """
        if not verified_data:
            return False
        
        # If the reference has authors, the verified data should also have authors
        cited_authors = reference.get('authors', [])
        found_authors = verified_data.get('authors', [])
        
        # If we cited authors but found none, the data is incomplete
        if cited_authors and not found_authors:
            logger.debug(f"Enhanced Hybrid: Data incomplete - cited authors {cited_authors} but found none")
            return False
        
        return True
    
    def _merge_arxiv_with_semantic_scholar(
        self,
        arxiv_data: Dict[str, Any],
        arxiv_errors: List[Dict[str, Any]],
        arxiv_url: str,
        ss_data: Dict[str, Any],
        ss_errors: List[Dict[str, Any]],
        ss_url: str,
        reference: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """
        Merge ArXiv verification results with Semantic Scholar data.
        
        ArXiv is authoritative for title/author/year, but Semantic Scholar
        provides venue information and additional URLs (DOI, S2 page).
        
        Args:
            arxiv_data: Verified data from ArXiv
            arxiv_errors: Errors/warnings from ArXiv verification
            arxiv_url: ArXiv URL
            ss_data: Data from Semantic Scholar
            ss_errors: Errors from Semantic Scholar (used for venue checking)
            ss_url: Semantic Scholar URL
            reference: Original reference
            
        Returns:
            Tuple of (merged_data, merged_errors)
        """
        merged_data = dict(arxiv_data) if arxiv_data else {}
        merged_errors = list(arxiv_errors) if arxiv_errors else []
        
        if not ss_data:
            return merged_data, merged_errors
        
        # Add Semantic Scholar URL to external IDs
        if 'externalIds' not in merged_data:
            merged_data['externalIds'] = {}
        
        ss_external_ids = ss_data.get('externalIds', {})
        
        # Add S2 paper ID
        if ss_data.get('paperId'):
            merged_data['externalIds']['S2PaperId'] = ss_data['paperId']
        
        # Add DOI if available from Semantic Scholar
        if ss_external_ids.get('DOI') and not merged_data['externalIds'].get('DOI'):
            merged_data['externalIds']['DOI'] = ss_external_ids['DOI']
        
        # Store Semantic Scholar URL
        merged_data['_semantic_scholar_url'] = ss_url
        
        # Check for venue mismatch - if paper was published at a venue but citation only says arXiv
        ss_venue = ss_data.get('venue', '')
        cited_venue = reference.get('venue', reference.get('journal', '')).strip().lower()
        
        # Normalize ArXiv venue names
        is_cited_as_arxiv = (
            not cited_venue or 
            cited_venue in ['arxiv', 'arxiv preprint', 'arxiv.org', 'preprint']
        )
        
        # Check if Semantic Scholar shows a real publication venue
        if ss_venue and is_cited_as_arxiv:
            # Ignore generic/empty venues
            ss_venue_lower = ss_venue.lower().strip()
            is_real_venue = (
                ss_venue_lower and 
                ss_venue_lower not in ['arxiv', 'arxiv.org', 'preprint', ''] and
                not ss_venue_lower.startswith('arxiv')
            )
            
            if is_real_venue:
                # This paper was published at a venue but is only cited as arXiv
                logger.debug(f"Enhanced Hybrid: Paper published at '{ss_venue}' but cited as arXiv")
                merged_errors.append({
                    'warning_type': 'venue',
                    'warning_details': f"Paper was published at venue but cited as arXiv preprint:\n       cited:       arXiv\n       source says: {ss_venue}",
                    'ref_venue_correct': ss_venue
                })
                # Also add the venue to merged data
                merged_data['venue'] = ss_venue
        
        return merged_data, merged_errors

    def _has_major_author_discrepancy(self, errors):
        """Check if errors indicate a major author discrepancy.
        
        A major discrepancy means the DB entry's authors are completely
        different from the cited authors — suggesting a corrupt or wrong
        database entry (e.g., S2 duplicate with fabricated authors).
        
        Returns True only when there's zero overlap between cited and
        actual author last names, indicating the DB matched the wrong paper.
        """
        for error in errors:
            if error.get('error_type') != 'author':
                continue
            details = error.get('error_details', '')
            actual_str = error.get('ref_authors_correct', '')
            if not actual_str or not details:
                continue
            # Only flag if it says no authors matched at all.
            details_lower = details.lower()
            if 'no matching authors' in details_lower:
                logger.debug(
                    "Enhanced Hybrid: Major author discrepancy — no cited authors overlap with actual '%s'",
                    actual_str,
                )
                return True
            if 'not found in author list' not in details:
                continue
            # Extract cited author name from the error details
            # Format: "Author 1 mismatch\n       cited:  Name (not found...)\n       actual: ..."
            import re
            cited_match = re.search(r'cited:\s+(.+?)(?:\s+\(not found)', details)
            if not cited_match:
                continue
            cited_name = cited_match.group(1).strip().lower()
            actual_names = actual_str.lower()
            # Extract last names from cited author
            cited_parts = cited_name.split()
            # Check if ANY part of the cited name appears in actual authors
            has_overlap = False
            for part in cited_parts:
                if len(part) > 2 and part in actual_names:
                    has_overlap = True
                    break
            if not has_overlap:
                logger.debug(f"Enhanced Hybrid: Major author discrepancy — cited '{cited_name}' has no overlap with actual '{actual_str}'")
                return True
        return False

    @staticmethod
    def _normalize_arxiv_id_for_compare(arxiv_id: Any) -> str:
        return re.sub(r'v\d+$', '', str(arxiv_id or '').strip().rstrip('.'), flags=re.IGNORECASE).lower()

    def _semantic_scholar_arxiv_fast_path_ok(
        self,
        reference: Dict[str, Any],
        verified_data: Optional[Dict[str, Any]],
        errors: Optional[List[Dict[str, Any]]],
    ) -> bool:
        """Return True when SS safely confirmed an explicit ArXiv citation."""
        if not verified_data:
            return False

        blocking_error_types = {'title', 'arxiv_id', 'unverified'}
        if any(error.get('error_type') in blocking_error_types for error in (errors or [])):
            return False

        if not self.arxiv_citation or not hasattr(self.arxiv_citation, 'extract_arxiv_id'):
            return False
        cited_arxiv_id, _ = self.arxiv_citation.extract_arxiv_id(reference)
        if not cited_arxiv_id:
            return False

        external_ids = verified_data.get('externalIds') or {}
        if not isinstance(external_ids, dict):
            return False
        found_arxiv_id = external_ids.get('ArXiv') or external_ids.get('arxiv')
        if not found_arxiv_id:
            return False

        return (
            self._normalize_arxiv_id_for_compare(cited_arxiv_id)
            == self._normalize_arxiv_id_for_compare(found_arxiv_id)
        )

    def _verify_arxiv_parallel(self, reference, failed_apis, attempted_apis):
        """Run ArXiv citation + Semantic Scholar API in parallel for ArXiv refs.
        
        Called after local DB was tried and either failed or had discrepancies.
        ArXiv BibTeX is the authoritative source for authors/title.
        S2 API provides venue metadata for merging.
        
        Returns result tuple or None if both failed.
        """
        logger.debug("Enhanced Hybrid: ArXiv reference — running ArXiv citation + Semantic Scholar in parallel")
        
        future_to_name = {}
        api_instance_lookup = {
            'arxiv_citation': self.arxiv_citation,
            'semantic_scholar': self.semantic_scholar,
        }
        arxiv_result = None
        ss_result = None

        pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="HybridAPI")
        try:
            if self.arxiv_citation:
                self._append_attempted_api(attempted_apis, 'arxiv_citation')
                future_to_name[pool.submit(
                    self._try_api, 'arxiv_citation', self.arxiv_citation, reference
                )] = 'arxiv_citation'
            if self.semantic_scholar:
                self._append_attempted_api(attempted_apis, 'semantic_scholar')
                future_to_name[pool.submit(
                    self._try_api, 'semantic_scholar', self.semantic_scholar, reference
                )] = 'semantic_scholar'

            for future in as_completed(future_to_name):
                name = future_to_name[future]
                # F-08: Mirror the try/except pattern used by
                # _verify_non_arxiv_parallel. A CancelledError (or any other
                # exception) propagating from future.result() during pool
                # shutdown otherwise surfaces as check_failed instead of being
                # recorded as a tracked failure.
                if future.cancelled():
                    # Cancelled before it could run; nothing to record.
                    continue
                try:
                    verified_data, errors, url, success, failure_type, failure_detail = future.result()
                except (Exception, CancelledError) as exc:
                    logger.debug(
                        f"Enhanced Hybrid: {name} future raised: {exc}"
                    )
                    failed_apis.append({
                        'name': name,
                        'instance': api_instance_lookup.get(name),
                        'failure_type': 'other',
                        'failure_detail': self._format_failure_detail(
                            name, 'other', str(exc) or None,
                        ),
                        'active': True,
                    })
                    continue

                if name == 'arxiv_citation':
                    if success:
                        arxiv_result = (verified_data, errors, url)
                    elif failure_type not in ('none', 'not_found'):
                        failed_apis.append({
                            'name': 'arxiv_citation',
                            'instance': self.arxiv_citation,
                            'failure_type': failure_type,
                            'failure_detail': failure_detail,
                            'active': True,
                        })
                elif name == 'semantic_scholar':
                    if success:
                        ss_result = (verified_data, errors, url)
                        if self._semantic_scholar_arxiv_fast_path_ok(
                            reference, verified_data, errors,
                        ):
                            # I9 fast-path event: SS confirmed the cited
                            # arXiv ID before the ArXiv BibTeX enrichment
                            # completed, and the SS result is clean enough
                            # to return without the merge. Best-effort
                            # cancel the still-running ArXiv future (most
                            # of the time it has already started and
                            # ``cancel()`` returns False — the orchestrator
                            # `wait=False` shutdown in the finally block
                            # picks up the actual reaping). Bump the
                            # counter by one **early-exit event**, NOT by
                            # the number of futures that ``cancel()``
                            # claimed to cancel — that always-zero metric
                            # was misleading.
                            for pending_future in future_to_name:
                                if pending_future is future:
                                    continue
                                if not pending_future.done():
                                    pending_future.cancel()
                            with self._api_time_lock:
                                self._fanout_cancelled_count += 1
                            logger.debug(
                                "Enhanced Hybrid: Semantic Scholar confirmed "
                                "explicit ArXiv ID; returning before slow "
                                "ArXiv BibTeX enrichment"
                            )
                            return ss_result
                    elif failure_type not in ('none', 'not_found'):
                        failed_apis.append({
                            'name': 'semantic_scholar',
                            'instance': self.semantic_scholar,
                            'failure_type': failure_type,
                            'failure_detail': failure_detail,
                            'active': True,
                        })
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        # Merge results
        if arxiv_result and ss_result:
            ss_data, ss_errors, ss_url = ss_result
            if ss_data:
                ss_venue = self.semantic_scholar.get_venue_from_paper_data(ss_data)
                if ss_venue and 'arxiv' in ss_venue.lower():
                    logger.debug("Enhanced Hybrid: Semantic Scholar only found ArXiv venue, skipping merge")
                    return arxiv_result
            arxiv_data, arxiv_errors, arxiv_url = arxiv_result
            merged_data, merged_errors = self._merge_arxiv_with_semantic_scholar(
                arxiv_data, arxiv_errors, arxiv_url,
                ss_data, ss_errors, ss_url,
                reference)
            return merged_data, merged_errors, arxiv_url
        
        if arxiv_result:
            return arxiv_result
        if ss_result:
            return ss_result
        return None

    def _handle_arxiv_result(self, result, reference):
        """Return an ArXiv verification result, short-circuiting wrong IDs.

        The ArXiv citation checker is authoritative for an explicit cited
        ArXiv ID.  A title error with very low similarity means that ID points
        at a different paper, so do not let a later title search against a
        database mask the bad cited URL.
        """
        verified_data, errors, url = result

        has_title_error = any(
            e.get('error_type') == 'title' for e in (errors or [])
        )
        if has_title_error:
            cited_title = reference.get('title', 'unknown')
            actual_title = (verified_data or {}).get('title', 'unknown')
            # Compute similarity to distinguish "completely different paper"
            # from "same paper, revised title between versions". Truly
            # different papers score 0.0-0.1; revised titles score higher.
            from refchecker.utils.text_utils import compare_titles_with_latex_cleaning
            title_sim = compare_titles_with_latex_cleaning(cited_title, actual_title)
            if title_sim < 0.25:
                arxiv_url = reference.get('cited_url') or reference.get('url', '') or url
                logger.debug(
                    f"Enhanced Hybrid: ArXiv URL points to a different paper "
                    f"(cited: '{cited_title}', actual: '{actual_title}', "
                    f"sim={title_sim:.2f}) — returning as unverified"
                )
                return None, [
                    {
                        'error_type': 'unverified',
                        'error_details': f'Could not verify: {cited_title}',
                    },
                    {
                        'error_type': 'url',
                        'error_details': f'Cited URL does not reference this paper: {arxiv_url}',
                    },
                ], arxiv_url

            logger.debug(
                f"Enhanced Hybrid: ArXiv title mismatch but titles "
                f"are similar (sim={title_sim:.2f}), treating as "
                f"version update: '{cited_title}' vs '{actual_title}'"
            )

        return result

    def _build_cited_for_resolver(self, reference: Dict[str, Any]) -> Dict[str, Any]:
        """Build the cited-reference payload that ``is_acceptable_candidate``
        expects (title/authors/year/doi/arxiv_id/venue).

        ``reference`` may carry the DOI in either ``doi`` or inside ``url``;
        the resolver only cares about ``doi``/``arxiv_id`` for short-circuit
        accepts, so it's fine if either is missing.
        """
        from refchecker.utils.doi_utils import extract_doi_from_url
        from refchecker.utils.url_utils import extract_arxiv_id_from_url

        doi = reference.get('doi')
        if not doi:
            for url_field in ('url', 'cited_url'):
                candidate = reference.get(url_field) or ''
                if candidate:
                    doi = extract_doi_from_url(candidate)
                    if doi:
                        break

        arxiv_id = None
        for url_field in ('url', 'cited_url', 'venue'):
            candidate = reference.get(url_field) or ''
            if candidate:
                arxiv_id = extract_arxiv_id_from_url(candidate)
                if arxiv_id:
                    break

        return {
            'title': reference.get('title') or '',
            'authors': reference.get('authors') or [],
            'year': reference.get('year'),
            'venue': reference.get('venue') or reference.get('journal') or '',
            'doi': doi,
            'arxiv_id': arxiv_id,
        }

    def _is_identity_acceptable(
        self,
        cited_for_resolver: Dict[str, Any],
        verified_data: Optional[Dict[str, Any]],
    ) -> bool:
        """Run the identity resolver over a candidate verified_data payload.

        Returns False (without raising) on import errors, malformed
        candidates, or any exception in the resolver — those should not
        bring down parallel fallback; they just mean "treat as unacceptable
        and continue waiting on the other sources".
        """
        if not isinstance(verified_data, dict):
            return False
        try:
            from refchecker.core.identity_resolver import is_acceptable_candidate
            decision = is_acceptable_candidate(cited_for_resolver, verified_data)
            return bool(decision.accepted)
        except Exception as exc:  # pragma: no cover — defensive
            # F-10: Surface utility exceptions (e.g. Unicode normalization
            # errors in calculate_title_similarity) at WARNING so they're
            # visible in production without enabling DEBUG-level logs.
            logger.warning(
                f"Enhanced Hybrid: identity resolver raised {exc!r}; "
                f"treating candidate as unacceptable"
            )
            return False

    def _verify_non_arxiv_parallel(self, reference, failed_apis, attempted_apis, skip_ss: bool = False):
        """Try Semantic Scholar first (highest hit rate), then fallback APIs in parallel.

        Returns (result, incomplete_results) where result is a complete
        (verified_data, errors, url) tuple or None, and incomplete_results
        is a dict of {'crossref': ..., 'openalex': ...} for Phase 3 fallback.
        incomplete_results are kept as local variables to avoid thread-safety
        issues when multiple threads share the same checker instance.

        Fallback orchestration uses ``concurrent.futures.as_completed`` so
        the first acceptable result (identity-resolver-approved) wins; we
        cancel pending futures and return without waiting on slower sources.
        Source priority (crossref > openalex > dblp > acl_anthology >
        cn_papers) is only used as a tiebreaker for the "no acceptable
        result" path.
        """
        last_crossref_result = None
        last_openalex_result = None

        # Pre-compute the identity-resolver payload once. Used by both the
        # SS-first happy path (I2 gate below) and the fan-out loop further
        # down. Cheap (string copies + DOI/arxiv ID extraction), so doing it
        # eagerly is fine even when SS short-circuits the request.
        cited_for_resolver = self._build_cited_for_resolver(reference)

        # Try Semantic Scholar first — it succeeds ~92% of the time.
        # Skip SS when the local DB (233M papers) already returned not_found:
        # if it's not in the DB, it's almost certainly not on the SS API either,
        # and the API call just wastes time and rate-limit budget.
        if self.semantic_scholar and not skip_ss:
            self._append_attempted_api(attempted_apis, 'semantic_scholar')
            verified_data, errors, url, success, failure_type, failure_detail = self._try_api('semantic_scholar', self.semantic_scholar, reference)
            if success:
                if self._is_data_complete(verified_data, reference):
                    # I2: previously the SS-first happy path returned on the
                    # `_is_data_complete` shape check alone, bypassing the
                    # IdentityResolver gate that the fan-out applies to every
                    # candidate. The 39-ref baseline showed wrong-paper risks
                    # on this path (a candidate with the right shape but
                    # mismatched first author / title can leak through).
                    # Now the gate runs here too: on rejection we fall through
                    # to the fan-out so a different source gets a chance,
                    # instead of returning a confidently-wrong match.
                    if self._is_identity_acceptable(cited_for_resolver, verified_data):
                        return (verified_data, errors, url), {}
                    with self._api_time_lock:
                        self._identity_rejected_count += 1
                    logger.debug(
                        "Enhanced Hybrid: SS returned a complete candidate "
                        "but IdentityResolver rejected it; falling through "
                        "to fan-out so other sources get a chance"
                    )
            elif failure_type not in ('none', 'not_found'):
                failed_apis.append({
                    'name': 'semantic_scholar',
                    'instance': self.semantic_scholar,
                    'failure_type': failure_type,
                    'failure_detail': failure_detail,
                    'active': True,
                })
        
        # SS failed or incomplete — fire remaining APIs in parallel
        fallback_apis = []
        if self.crossref:
            fallback_apis.append(('crossref', self.crossref))
        if self.openalex:
            fallback_apis.append(('openalex', self.openalex))
        if self.dblp:
            fallback_apis.append(('dblp', self.dblp))
        if self.acl_anthology:
            fallback_apis.append(('acl_anthology', self.acl_anthology))
        if self.cn_papers:
            fallback_apis.append(('cn_papers', self.cn_papers))

        if fallback_apis:
            # Stop-on-first-acceptable parallel orchestration.
            #
            # Previous behavior: submit() all fallback APIs, then iterate
            # ``futures[name].result()`` in a fixed priority order. Because
            # ``.result()`` is blocking, a slow CrossRef delayed an
            # already-arrived OpenAlex hit; and we never cancelled pending
            # futures even after a clearly-acceptable answer.
            #
            # New behavior: as_completed() yields futures in completion
            # order. For each, we run the result through the identity
            # resolver (the same one used by individual checkers) plus the
            # local data-completeness check. The FIRST acceptable result
            # wins — pending futures are cancelled and we return.
            #
            # Priority order ('crossref' > 'openalex' > ...) is preserved
            # only as a deterministic tiebreaker for the "no acceptable
            # result" path: we still keep last_crossref_result /
            # last_openalex_result for Phase 3 to consume, and dblp /
            # acl_anthology / cn_papers retain their relative weight when
            # we have to pick a best-of-incomplete fallback.
            logger.debug(
                f"Enhanced Hybrid: SS failed, launching {len(fallback_apis)} "
                f"fallback APIs in parallel (stop on first acceptable)"
            )
            api_instance_lookup = dict(fallback_apis)
            # cn_papers last: generic stack already covers DOI-bearing Chinese
            # papers via CrossRef; cn_papers only kicks in when nothing else
            # matches (and short-circuits to None for non-Chinese refs anyway).
            priority = ['crossref', 'openalex', 'dblp', 'acl_anthology', 'cn_papers']

            # cited_for_resolver is pre-computed at the top of this function
            # (I2: shared between SS-first gate and fan-out loop).
            # ThreadPoolExecutor is used directly (not via ``with``) so we can
            # cancel pending futures the moment we find an acceptable hit,
            # then shut the pool down without waiting on cancelled work.
            pool = ThreadPoolExecutor(
                max_workers=len(fallback_apis),
                thread_name_prefix="HybridAPI",
            )
            try:
                future_to_name = {}
                for api_name, api_instance in fallback_apis:
                    self._append_attempted_api(attempted_apis, api_name)
                    future_to_name[pool.submit(
                        self._try_api, api_name, api_instance, reference
                    )] = api_name

                accepted_result = None
                # complete_but_unacceptable holds (api_name, payload) tuples
                # for successes that passed _is_data_complete but failed the
                # identity resolver. Used to fall back to a "best non-rejected
                # candidate" when no source delivered an acceptable hit.
                complete_but_unacceptable: List[Tuple[str, Tuple]] = []

                for future in as_completed(future_to_name):
                    api_name = future_to_name[future]
                    if future.cancelled():
                        # Cancelled before it could run — nothing to record.
                        continue
                    try:
                        verified_data, errors, url, success, failure_type, failure_detail = future.result()
                    except Exception as exc:
                        # _try_api shouldn't raise (it catches everything), but
                        # be defensive: log and treat as 'other' failure.
                        logger.debug(
                            f"Enhanced Hybrid: {api_name} future raised: {exc}"
                        )
                        failed_apis.append({
                            'name': api_name,
                            'instance': api_instance_lookup[api_name],
                            'failure_type': 'other',
                            'failure_detail': self._format_failure_detail(
                                api_name, 'other', str(exc) or None,
                            ),
                            'active': True,
                        })
                        continue

                    if not success and failure_type not in ('none', 'not_found'):
                        failed_apis.append({
                            'name': api_name,
                            'instance': api_instance_lookup[api_name],
                            'failure_type': failure_type,
                            'failure_detail': failure_detail,
                            'active': True,
                        })
                        continue

                    if not success:
                        continue

                    # We have a successful API result. Decide whether it's
                    # acceptable: data must be complete AND identity-resolved.
                    payload = (verified_data, errors, url)
                    if not self._is_data_complete(verified_data, reference):
                        if api_name == 'crossref':
                            last_crossref_result = payload
                        elif api_name == 'openalex':
                            last_openalex_result = payload
                        continue

                    if self._is_identity_acceptable(cited_for_resolver, verified_data):
                        accepted_result = payload
                        break

                    # Complete data, but identity resolver rejected. Save for
                    # the tiebreaker step (preferred sources first).
                    with self._api_time_lock:
                        self._identity_rejected_count += 1
                    complete_but_unacceptable.append((api_name, payload))
                    if api_name == 'crossref':
                        last_crossref_result = payload
                    elif api_name == 'openalex':
                        last_openalex_result = payload

                if accepted_result is not None:
                    # Fan-out early-exit event: an acceptable candidate was
                    # found via as_completed before all other futures had a
                    # chance to finish. Best-effort cancel the still-running
                    # futures (``cancel()`` typically returns False because
                    # they're already executing — that's why we don't gate
                    # the counter on the return value). Bump the counter by
                    # one early-exit event, mirroring the I9 fast-path
                    # accounting in ``_verify_arxiv_parallel``.
                    for pending_future, pending_name in future_to_name.items():
                        if pending_future is future:
                            continue
                        if not pending_future.done():
                            pending_future.cancel()
                    with self._api_time_lock:
                        self._fanout_cancelled_count += 1
                    return accepted_result, {}

                # No acceptable result. If something passed completeness but
                # failed identity, prefer the priority-ordered first. We do
                # NOT return it as the final answer here (existing behavior
                # only returned data-complete + good results in the parallel
                # block); incomplete/unaccepted results still flow into
                # last_crossref_result / last_openalex_result for Phase 3.
                if complete_but_unacceptable:
                    complete_by_name = dict(complete_but_unacceptable)
                    best_name = None
                    for preferred in priority:
                        if preferred in complete_by_name:
                            best_name = preferred
                            logger.debug(
                                f"Enhanced Hybrid: no source produced an "
                                f"acceptable candidate; best non-rejected "
                                f"by priority was {preferred}"
                            )
                            break
                    # F-03: Surface the near-miss in ``failed_apis`` so the
                    # final "unverified" error detail mentions that a
                    # candidate was found and rejected by the identity
                    # resolver (title/author mismatch), instead of saying
                    # "not found anywhere". Distinguishes a fabricated
                    # citation from real-but-mislabelled metadata.
                    if best_name is not None:
                        failed_apis.append({
                            'name': best_name,
                            'instance': api_instance_lookup.get(best_name),
                            'failure_type': 'identity_rejected',
                            'failure_detail': self._format_failure_detail(
                                best_name,
                                'other',
                                'found a candidate but identity resolver '
                                'rejected it (title/author mismatch)',
                            ),
                            'active': True,
                        })
            finally:
                # wait=False so cancelled futures don't hold us up; running
                # futures will still finish in the background (the pool
                # cleans up its threads either way).
                pool.shutdown(wait=False)

        arxiv_title_result = self._try_arxiv_title_search(reference, attempted_apis)
        if arxiv_title_result is not None:
            return arxiv_title_result, {}
        
        # Try OpenReview as a secondary step (not parallelized — rare path)
        if self.openreview:
            if hasattr(self.openreview, 'is_openreview_reference') and self.openreview.is_openreview_reference(reference):
                self._append_attempted_api(attempted_apis, 'openreview')
                verified_data, errors, url, success, failure_type, failure_detail = self._try_api('openreview', self.openreview, reference)
                if success:
                    return (verified_data, errors, url), {}
                if failure_type not in ('none', 'not_found'):
                    failed_apis.append({
                        'name': 'openreview',
                        'instance': self.openreview,
                        'failure_type': failure_type,
                        'failure_detail': failure_detail,
                        'active': True,
                    })
            elif hasattr(self.openreview, 'verify_reference_by_search'):
                venue = reference.get('venue', reference.get('journal', '')).lower()
                openreview_venues = ['iclr', 'icml', 'neurips', 'nips', 'aaai', 'ijcai',
                    'international conference on learning representations',
                    'international conference on machine learning',
                    'neural information processing systems']
                if any(v in venue for v in openreview_venues):
                    self._append_attempted_api(attempted_apis, 'openreview')
                    verified_data, errors, url, success, failure_type, failure_detail = self._try_openreview_search(reference)
                    if success:
                        return (verified_data, errors, url), {}
                    if failure_type not in ('none', 'not_found'):
                        failed_apis.append({
                            'name': 'openreview',
                            'instance': self.openreview,
                            'failure_type': failure_type,
                            'failure_detail': failure_detail,
                            'active': True,
                        })
        
        # Return None with any incomplete results for Phase 3 fallback
        incomplete = {}
        if last_crossref_result:
            incomplete['crossref'] = last_crossref_result
        if last_openalex_result:
            incomplete['openalex'] = last_openalex_result
        return None, incomplete

    def _try_arxiv_title_search(self, reference, attempted_apis):
        """Try ArXiv title search for non-ArXiv citations before loose venue fallbacks."""
        if not self.arxiv_citation or not hasattr(self.arxiv_citation, 'find_arxiv_id_by_title'):
            return None

        title = reference.get('title', '').strip()
        if not title:
            return None

        try:
            arxiv_id, _ = self.arxiv_citation.extract_arxiv_id(reference)
        except Exception:
            arxiv_id = None
        if arxiv_id:
            return None

        try:
            arxiv_id = self.arxiv_citation.find_arxiv_id_by_title(
                title,
                authors=reference.get('authors', []),
                year=reference.get('year'),
            )
        except Exception as exc:
            logger.debug("Enhanced Hybrid: ArXiv title search failed: %s", exc)
            return None

        if not arxiv_id:
            return None

        arxiv_reference = dict(reference)
        arxiv_reference['url'] = f'https://arxiv.org/abs/{arxiv_id}'
        self._append_attempted_api(attempted_apis, 'arxiv_citation')
        verified_data, errors, url, success, _failure_type, _failure_detail = self._try_api(
            'arxiv_citation',
            self.arxiv_citation,
            arxiv_reference,
        )
        if success and verified_data is not None:
            logger.debug("Enhanced Hybrid: ArXiv title search verification succeeded for %s", arxiv_id)
            return verified_data, errors, url
        return None

    # ------------------------------------------------------------------
    # Post-verification checks (shared by CLI, WebUI, and bulk paths)
    # ------------------------------------------------------------------

    def _extract_verified_arxiv_id(
        self,
        reference: Dict[str, Any],
        verified_data: Optional[Dict[str, Any]],
        url: Optional[str],
    ) -> Optional[str]:
        """Return the best ArXiv ID available from reference or verified data."""
        from refchecker.utils.url_utils import extract_arxiv_id_from_url

        for candidate in (
            reference.get('url'),
            reference.get('cited_url'),
            reference.get('venue'),
            url,
        ):
            arxiv_id = extract_arxiv_id_from_url(candidate or '')
            if arxiv_id:
                return arxiv_id

        if verified_data:
            ext = verified_data.get('externalIds') or {}
            arxiv_id = ext.get('ArXiv') or ext.get('arxiv')
            if arxiv_id:
                return str(arxiv_id)

        return None

    def _apply_arxiv_version_warnings(
        self,
        verified_data: Optional[Dict[str, Any]],
        errors: List[Dict[str, Any]],
        url: Optional[str],
        reference: Dict[str, Any],
    ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
        """Convert version-only ArXiv metadata mismatches to warnings.

        This normalizes the result at the shared checker layer so CLI, bulk,
        and WebUI all see the same warning-only record before any presentation
        or hallucination code runs.
        """
        if not self.arxiv_citation or not errors:
            return verified_data, errors, url
        if any(e.get('warning_type') and 'update' in e.get('warning_type', '').lower() for e in errors):
            return verified_data, errors, url

        arxiv_id = self._extract_verified_arxiv_id(reference, verified_data, url)
        if not arxiv_id:
            return verified_data, errors, url

        try:
            arxiv_ref = dict(reference)
            arxiv_ref['url'] = f'https://arxiv.org/abs/{arxiv_id}'
            arxiv_data, arxiv_errors, arxiv_url = self.arxiv_citation.verify_reference(arxiv_ref)
        except Exception as exc:
            logger.debug("Enhanced Hybrid: shared ArXiv version check failed: %s", exc)
            return verified_data, errors, url

        if not arxiv_data or not arxiv_errors:
            return verified_data, errors, url

        has_version_warning = any(
            e.get('warning_type') and 'update' in e.get('warning_type', '').lower()
            for e in arxiv_errors
        )
        has_real_error = any(e.get('error_type') for e in arxiv_errors)
        if not has_version_warning or has_real_error:
            return verified_data, errors, url

        annotated_data = self._annotate_match_source(
            arxiv_data,
            'arxiv_citation',
            self.arxiv_citation,
        )
        logger.debug(
            "Enhanced Hybrid: ArXiv version update converted errors to warnings for %s",
            arxiv_id,
        )
        return annotated_data, arxiv_errors, arxiv_url or url

    def _check_arxiv_id_mismatch(self, reference: Dict[str, Any],
                                  verified_data: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Check if the cited ArXiv ID actually points to the cited paper.

        Returns a list of errors (arxiv_id or title type) if there's a
        mismatch, or an empty list if the ID is correct or absent.
        """
        from refchecker.utils.url_utils import extract_arxiv_id_from_url
        from refchecker.utils.text_utils import calculate_title_similarity, compare_authors

        ref_arxiv_id = None
        if reference.get('url') and 'arxiv.org/abs/' in reference['url']:
            ref_arxiv_id = extract_arxiv_id_from_url(reference['url'])
        if not ref_arxiv_id and reference.get('venue'):
            ref_arxiv_id = extract_arxiv_id_from_url(reference['venue'])
        if not ref_arxiv_id:
            return []

        # Look up what the ArXiv ID actually points to
        actual_paper = None
        if self.arxiv_citation:
            try:
                actual_data, _, _ = self.arxiv_citation.verify_reference(
                    {'url': f'https://arxiv.org/abs/{ref_arxiv_id}',
                     'title': '', 'authors': [], 'raw_text': ''}
                )
                if actual_data:
                    actual_paper = actual_data
            except Exception:
                pass

        # Check verified_data for ArXiv ID mismatch
        if verified_data:
            ext = verified_data.get('externalIds', {})
            correct_id = ext.get('ArXiv') or ext.get('arxiv')
            if correct_id and ref_arxiv_id != correct_id:
                return [{'error_type': 'arxiv_id',
                         'error_details': f"Incorrect ArXiv ID: ArXiv ID {ref_arxiv_id} should be {correct_id}"}]

        if not actual_paper:
            return []

        expected_title = reference.get('title', '').strip()
        if not expected_title:
            return []

        actual_title = actual_paper.get('title', '')
        title_sim = calculate_title_similarity(expected_title.lower(), actual_title.lower())

        if title_sim < 0.4:
            # Titles very different — check authors to distinguish wrong ID vs inaccurate title
            expected_authors = reference.get('authors', [])
            actual_authors_raw = actual_paper.get('authors', [])
            actual_author_names = [
                a.get('name', str(a)) if isinstance(a, dict) else str(a)
                for a in actual_authors_raw
            ]
            authors_match = False
            if expected_authors and actual_author_names:
                try:
                    authors_match, _ = compare_authors(expected_authors, actual_author_names)
                except Exception:
                    pass
            if authors_match:
                return [{'error_type': 'title',
                         'error_details': f"Inaccurate title: cited as '{expected_title}' but ArXiv paper is titled '{actual_title}'"}]
            else:
                return [{'error_type': 'arxiv_id',
                         'error_details': f"Incorrect ArXiv ID: ArXiv ID {ref_arxiv_id} points to '{actual_title}'"}]
        return []

    def _try_arxiv_re_verify(self, errors: List[Dict[str, Any]],
                              verified_data: Optional[Dict[str, Any]],
                              reference: Dict[str, Any]) -> Optional[Tuple]:
        """Re-verify against ArXiv when the DB likely matched the wrong paper.

        Triggers when there's an author error with ≤10% overlap (catastrophic
        mismatch). Returns (errors, url, verified_data) on success, or None.
        """
        author_err = next(
            (e for e in errors if (e.get('error_type') or '').lower() == 'author'),
            None,
        )
        if author_err is None:
            return None

        cited_authors = author_err.get('ref_authors_cited', '')
        correct_authors = author_err.get('ref_authors_correct', '')
        if not cited_authors:
            ref_authors = reference.get('authors', [])
            cited_authors = ', '.join(
                a.get('name', a) if isinstance(a, dict) else str(a)
                for a in ref_authors
            ) if isinstance(ref_authors, list) else str(ref_authors)
        if not cited_authors or not correct_authors:
            return None

        from refchecker.core.hallucination_policy import _compute_author_overlap
        overlap = _compute_author_overlap(cited_authors, correct_authors)

        # Trigger re-verification when:
        # 1. Catastrophic mismatch (≤10% overlap — wrong paper matched), OR
        # 2. Cited has slightly MORE authors than the DB entry (1-2 extra)
        #    AND high overlap — S2/DB may have incomplete author data while
        #    ArXiv has the complete list.  Don't trigger for large differences
        #    (≥3 extra) as those indicate fabricated author lists.
        # 3. DB/S2 has MORE authors than cited AND high overlap — likely an
        #    ArXiv version update where authors were added in a newer version.
        #    The ArXiv version checker can match the cited authors to a
        #    historical version and convert the error to a warning.
        # 4. High overlap but first author differs — likely an author
        #    reordering between ArXiv versions (e.g. preprint vs published).
        cited_count = len([a for a in cited_authors.split(',') if a.strip()])
        correct_count = len([a for a in correct_authors.split(',') if a.strip()])
        cited_more = 0 < (cited_count - correct_count) <= 2
        correct_more = 0 < (correct_count - cited_count)

        # Check for first-author order change with high overall overlap
        first_author_differs = False
        if overlap is not None and overlap >= 0.8 and cited_count == correct_count:
            cited_first = cited_authors.split(',')[0].strip().lower() if cited_authors else ''
            correct_first = correct_authors.split(',')[0].strip().lower() if correct_authors else ''
            if cited_first and correct_first and cited_first != correct_first:
                first_author_differs = True

        if overlap is not None and overlap <= 0.1:
            logger.debug(
                "DB match has catastrophic author mismatch (%.0f%% overlap) — "
                "attempting ArXiv re-verification for '%s'",
                overlap * 100, reference.get('title', '')[:60],
            )
        elif cited_more and overlap is not None and overlap >= 0.5:
            logger.debug(
                "DB has fewer authors (%d) than cited (%d), overlap %.0f%% — "
                "attempting ArXiv re-verification for '%s'",
                correct_count, cited_count, overlap * 100,
                reference.get('title', '')[:60],
            )
        elif correct_more and overlap is not None and overlap >= 0.5:
            logger.debug(
                "DB has more authors (%d) than cited (%d), overlap %.0f%% — "
                "likely ArXiv version update, attempting ArXiv re-verification for '%s'",
                correct_count, cited_count, overlap * 100,
                reference.get('title', '')[:60],
            )
        elif first_author_differs:
            logger.debug(
                "First-author order change with %.0f%% overlap — "
                "attempting ArXiv re-verification for '%s'",
                overlap * 100, reference.get('title', '')[:60],
            )
        else:
            return None

        if not self.arxiv_citation:
            return None

        arxiv_id = None
        try:
            arxiv_id, _ = self.arxiv_citation.extract_arxiv_id(reference)
        except Exception:
            pass
        if not arxiv_id and verified_data:
            ext = verified_data.get('externalIds') or {}
            arxiv_id = ext.get('ArXiv') or ext.get('arxiv') or None

        if not arxiv_id:
            return None

        try:
            # Ensure the reference has an ArXiv URL for the citation checker
            re_ref = dict(reference)
            if not re_ref.get('url') or 'arxiv.org' not in re_ref.get('url', ''):
                re_ref['url'] = f'https://arxiv.org/abs/{arxiv_id}'
            arxiv_data, arxiv_errors, arxiv_url = self.arxiv_citation.verify_reference(re_ref)
            if arxiv_data is not None:
                arxiv_data = self._annotate_match_source(
                    arxiv_data,
                    'arxiv_citation',
                    self.arxiv_citation,
                )
                logger.debug("ArXiv re-verification succeeded for %s", arxiv_id)
                return arxiv_errors or [], arxiv_url, arxiv_data
        except Exception as exc:
            logger.debug("ArXiv re-verification failed: %s", exc)

        return None

    def _postprocess_verification(
        self,
        verified_data: Optional[Dict[str, Any]],
        errors: List[Dict[str, Any]],
        url: Optional[str],
        reference: Dict[str, Any],
    ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
        """Apply post-verification checks shared by all code paths.

        1. ArXiv re-verification for catastrophic author mismatches
        2. Independent ArXiv ID mismatch check
        3. Error formatting

        Called at the end of verify_reference() so CLI, WebUI, and bulk
        all get identical results.
        """
        # 1. ArXiv re-verify when the DB matched the wrong paper
        if errors and verified_data is not None:
            re_result = self._try_arxiv_re_verify(errors, verified_data, reference)
            if re_result is not None:
                errors, url, verified_data = re_result

        # 2. Convert ArXiv version-only metadata differences to warnings.
        if errors and verified_data is not None:
            verified_data, errors, url = self._apply_arxiv_version_warnings(
                verified_data, errors, url, reference,
            )

        # 3. Independent ArXiv ID check — skip when the hybrid checker
        #    already verified the paper with no errors (avoids false
        #    positives from paraphrased titles in the S2 API).
        #    Also skip when version checking already converted title errors
        #    to warnings (e.g., "title (v9 vs v10 update)") — the version
        #    checker has already handled the title discrepancy.
        if errors:  # only when there are existing errors
            already_has_arxiv = any(e.get('error_type') == 'arxiv_id' for e in errors)
            has_version_title_warning = any(
                'title' in (e.get('warning_type') or '').lower()
                and 'update' in (e.get('warning_type') or '').lower()
                for e in errors
            )
            if not already_has_arxiv and not has_version_title_warning:
                arxiv_errors = self._check_arxiv_id_mismatch(reference, verified_data)
                if arxiv_errors:
                    errors = (errors or []) + arxiv_errors

        return verified_data, errors or [], url

    def verify_reference(self, reference: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
        """Verify a reference and apply post-processing checks.

        This is the single entry point used by CLI, WebUI, and bulk paths.
        All verification logic lives here so every mode gets identical results.
        """
        verified_data, errors, url = self._verify_reference_core(reference)

        # Post-process: ArXiv re-verify, independent ArXiv ID check
        verified_data, errors, url = self._postprocess_verification(
            verified_data, errors, url, reference,
        )

        # Existence-verifier verdict layer: when a paper has been
        # identified, demote field-level metadata diffs (year, venue,
        # author-count) to info notes so they do not generate spurious
        # ❌/⚠️ on cite formatting differences across data sources.
        # Identity-level issues (title / first-author / no-matching-authors)
        # are preserved because they may indicate a wrong paper match.
        from refchecker.utils.error_utils import downgrade_field_diffs_to_info
        errors = downgrade_field_diffs_to_info(verified_data, errors, reference)

        return verified_data, errors, url

    def _verify_reference_core(self, reference: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
        """Core verification logic — parallel API calls + retries + fallbacks."""
        # Check if this is a URL-only reference (should skip verification)
        authors = reference.get('authors', [])
        if authors and "URL Reference" in authors:
            logger.debug("Enhanced Hybrid: Skipping verification for URL reference")
            return None, [], reference.get('cited_url') or reference.get('url')
        
        title = reference.get('title', '').strip()
        cited_url = reference.get('cited_url') or reference.get('url')
        if not title and cited_url:
            logger.debug(f"Enhanced Hybrid: Skipping verification for URL-only reference: {cited_url}")
            return None, [], cited_url
        
        failed_apis = []
        attempted_apis = []
        db_not_found = False
        incomplete_data = None
        is_arxiv = self.arxiv_citation and self.arxiv_citation.is_arxiv_reference(reference)
        
        # ── PHASE 1: Parallel API calls ──
        
        if is_arxiv:
            # For explicit ArXiv refs, the cited ArXiv ID/URL is the source of
            # truth. Verify it before local DB title search so a clean-looking
            # database match cannot hide a wrong cited ArXiv target.
            result = self._verify_arxiv_parallel(reference, failed_apis, attempted_apis)
            if result is not None:
                return self._handle_arxiv_result(result, reference)

            # ArXiv was unavailable or returned no result; fall back to local
            # DB lookups so offline/bulk runs can still verify by metadata.
            for local_key, _, local_checker in self._iter_local_db_checkers():
                self._append_attempted_api(attempted_apis, local_key)
                verified_data, errors, url, success, failure_type, failure_detail = self._try_api(
                    local_key,
                    local_checker,
                    reference,
                )
                if success:
                    if not self._has_major_author_discrepancy(errors):
                        return verified_data, errors, url
                    logger.debug(
                        "Enhanced Hybrid: %s has major author discrepancy for ArXiv ref, falling back to ArXiv citation",
                        local_key,
                    )
                elif failure_type == 'not_found' and local_key == 'local_s2':
                    # Only S2 local DB is treated as "global coverage" for skip-SS optimization.
                    # Other local DBs (OpenAlex/CrossRef/DBLP) are partial and should not suppress
                    # Semantic Scholar API attempts when they return not_found.
                    db_not_found = True
                elif failure_type not in ('none', 'not_found'):
                    failed_apis.append({
                        'name': local_key,
                        'instance': local_checker,
                        'failure_type': failure_type,
                        'failure_detail': failure_detail,
                        'active': True,
                    })
        else:
            # Non-ArXiv: try local DB first (instant), then parallel remote APIs
            for local_key, _, local_checker in self._iter_local_db_checkers():
                self._append_attempted_api(attempted_apis, local_key)
                verified_data, errors, url, success, failure_type, failure_detail = self._try_api(
                    local_key,
                    local_checker,
                    reference,
                )
                if success:
                    return verified_data, errors, url
                if failure_type not in ('none', 'not_found'):
                    failed_apis.append({
                        'name': local_key,
                        'instance': local_checker,
                        'failure_type': failure_type,
                        'failure_detail': failure_detail,
                        'active': True,
                    })
                elif failure_type == 'not_found' and local_key == 'local_s2':
                    # See note above: only local_s2 controls skip_ss behavior.
                    db_not_found = True
            
            # Skip SS API when the 233M-paper local DB returned not_found —
            # if it's not in the DB, it's almost certainly not on SS either.
            result, incomplete_data = self._verify_non_arxiv_parallel(reference, failed_apis, attempted_apis, skip_ss=db_not_found)
            if result is not None:
                return result
        
        # Store incomplete results for Phase 3 fallback (thread-safe: returned
        # as local values from _verify_non_arxiv_parallel, not shared state)
        crossref_result = incomplete_data.get('crossref') if incomplete_data else None
        openalex_result = incomplete_data.get('openalex') if incomplete_data else None
        
        # PHASE 2: If no API succeeded in Phase 1, retry failed APIs.
        # Skip retries when the local DB definitively returned not_found —
        # if a paper isn't in a 233M-paper database, retrying throttled
        # remote APIs is almost certainly wasted time and the main cause
        # of verification timeouts.
        if failed_apis and self.local_db and db_not_found:
            logger.debug(f"Enhanced Hybrid: Skipping Phase 2 retries — local DB (233M papers) returned not_found, retrying remote APIs is unlikely to help")
        elif failed_apis:
            logger.debug(f"Enhanced Hybrid: Phase 1 complete, no success. Retrying {len(failed_apis)} failed APIs")
            
            # Sort failed APIs to prioritize Semantic Scholar retries
            retryable_failures = [
                api for api in failed_apis
                if api.get('failure_type') in ('throttled', 'timeout', 'server_error') and api.get('active', True)
            ]
            semantic_scholar_retries = [api for api in retryable_failures if api['name'] == 'semantic_scholar']
            other_retries = [api for api in retryable_failures if api['name'] != 'semantic_scholar']
            
            # Try other APIs first, then Semantic Scholar with more aggressive retries
            retry_order = other_retries + semantic_scholar_retries
            
            for failed_api in retry_order:
                api_name = failed_api['name']
                api_instance = failed_api['instance']
                failure_type = failed_api['failure_type']

                # Use base delay for first retry of each API
                delay = min(self.retry_base_delay, self.max_retry_delay)
                
                # Add jitter to prevent thundering herd (±25% randomization)
                jitter = delay * 0.25 * (2 * random.random() - 1)
                final_delay = max(0.5, delay + jitter)
                
                logger.debug(f"Enhanced Hybrid: Waiting {final_delay:.1f}s before retrying {api_name} after {failure_type} failure")
                time.sleep(final_delay)
                with self._api_time_lock:
                    self._api_retry_sleep_time += final_delay
                
                logger.debug(f"Enhanced Hybrid: Retrying {api_name}")
                self._append_attempted_api(attempted_apis, api_name)
                verified_data, errors, url, success, retry_failure_type, retry_failure_detail = self._try_api(api_name, api_instance, reference, is_retry=True)
                if success:
                    logger.debug(f"Enhanced Hybrid: {api_name} succeeded on retry after {failure_type} (delay: {final_delay:.1f}s)")
                    return verified_data, errors, url

                failed_api['failure_type'] = retry_failure_type
                failed_api['failure_detail'] = retry_failure_detail
                failed_api['active'] = retry_failure_type not in ('none', 'not_found')
                
                # Semantic Scholar used to get two additional Phase 2 retries.
                # The 39-ref baseline showed those extra attempts dominated
                # p95/p99 latency, so SS now uses the same single retry budget
                # as every other remote source.
        
        # PHASE 3: If all APIs failed or returned incomplete data, use best available incomplete data as fallback
        incomplete_results = [r for r in [crossref_result, openalex_result] if r is not None]
        if incomplete_results:
            # Prefer CrossRef over OpenAlex for incomplete data (usually more reliable)
            best_incomplete = crossref_result if crossref_result else openalex_result
            logger.debug("Enhanced Hybrid: No complete data found, using incomplete data as fallback")
            return best_incomplete
        
        # If all APIs failed, return unverified with source tracking metadata
        active_failures = [api for api in failed_apis if api.get('active', True)]
        failed_count = len(active_failures)
        failed_api_names = {api['name'] for api in active_failures}
        failure_reason = self._build_unverified_error_details(attempted_apis, active_failures)
        sources_checked = len(attempted_apis)
        sources_negative = len([api_name for api_name in attempted_apis if api_name not in failed_api_names])
        
        if failed_count > 0:
            logger.debug(f"Enhanced Hybrid: Verification ended with {failed_count} active checker failures after {sources_checked} attempts")
        else:
            logger.debug("Enhanced Hybrid: All available APIs failed to verify reference")
        
        # PHASE 4: If the reference has a URL, try web page verification as final fallback.
        # This handles non-academic references (websites, datasets, tools) whose
        # cited URL is valid and contains the reference title.
        web_url = reference.get('cited_url') or reference.get('url', '')
        if web_url and web_url.startswith('http'):
            try:
                from refchecker.checkers.webpage_checker import WebPageChecker
                webpage_checker = WebPageChecker()
                wp_data, wp_errors, wp_url = webpage_checker.verify_raw_url_for_unverified_reference(reference)
                if wp_data:
                    logger.debug(f"Enhanced Hybrid: Web page verification succeeded for {web_url}")
                    return wp_data, wp_errors, wp_url
                else:
                    logger.debug(f"Enhanced Hybrid: Web page verification did not confirm reference")
                    # Build error list: include both a URL-specific error and the
                    # underlying unverified error so the user sees *why* it failed.
                    errors_out = []
                    if wp_errors:
                        subreason = wp_errors[0].get('error_details', '')
                        errors_out.append({
                            'error_type': 'unverified',
                            'error_details': failure_reason,
                            'sources_checked': sources_checked,
                            'sources_negative': sources_negative,
                        })
                        # Use specific message based on what went wrong
                        if 'non-existent' in subreason:
                            url_msg = f'Non-existent web page: {web_url}'
                        elif 'URL references paper' in subreason:
                            url_msg = f'Paper not verified but URL references paper: {web_url}'
                        else:
                            url_msg = f'Cited URL does not reference this paper: {web_url}'
                        errors_out.append({
                            'error_type': 'url' if 'URL references paper' not in subreason else 'unverified',
                            'error_details': url_msg,
                        })
                    else:
                        errors_out.append({
                            'error_type': 'unverified',
                            'error_details': failure_reason,
                            'sources_checked': sources_checked,
                            'sources_negative': sources_negative,
                        })
                    return None, errors_out, wp_url
            except Exception as exc:
                # F-05: Record the webpage-checker failure in ``failed_apis``
                # so the unverified error detail mentions it. Previously the
                # failure was only visible at DEBUG-level logs.
                self._append_attempted_api(attempted_apis, 'webpage')
                failed_apis.append({
                    'name': 'webpage',
                    'failure_type': 'other',
                    'failure_detail': self._format_failure_detail(
                        'webpage', 'other', str(exc) or None,
                    ),
                    'active': True,
                })
                logger.debug(f"Enhanced Hybrid: Web page verification failed: {exc}")
                # Rebuild the unverified-error summary now that the webpage
                # failure has been recorded, so the user sees it in the
                # final error detail.
                active_failures = [api for api in failed_apis if api.get('active', True)]
                failed_api_names = {api['name'] for api in active_failures}
                failure_reason = self._build_unverified_error_details(attempted_apis, active_failures)
                sources_checked = len(attempted_apis)
                sources_negative = len([api_name for api_name in attempted_apis if api_name not in failed_api_names])

        return None, [{
            'error_type': 'unverified',
            'error_details': failure_reason,
            'sources_checked': sources_checked,
            'sources_negative': sources_negative,
        }], None
    
    def _try_openreview_search(self, reference: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str], bool, str, str]:
        """
        Try to verify reference using OpenReview search
        
        Returns:
            Tuple of (verified_data, errors, url, success, failure_type, failure_detail)
        """
        if not self.openreview:
            return None, [], None, False, 'none', ''
        
        start_time = time.time()
        failure_type = 'none'
        
        try:
            verified_data, errors, url = self.openreview.verify_reference_by_search(reference)
            duration = time.time() - start_time
            
            # Consider it successful if we found data or verification errors
            success = verified_data is not None or len(errors) > 0
            self._update_api_stats('openreview', success, duration)
            
            if success:
                logger.debug(f"Enhanced Hybrid: OpenReview search successful in {duration:.2f}s, URL: {url}")
                return verified_data, errors, url, True, 'none', ''
            else:
                logger.debug(f"Enhanced Hybrid: OpenReview search found no results in {duration:.2f}s")
                return None, [], None, False, 'not_found', ''
                
        except requests.exceptions.Timeout as e:
            duration = time.time() - start_time
            self._update_api_stats('openreview', False, duration)
            failure_type = 'timeout'
            logger.debug(f"Enhanced Hybrid: OpenReview search timed out in {duration:.2f}s: {e}")
            return None, [], None, False, failure_type, self._format_failure_detail(
                'openreview',
                failure_type,
                str(e) or None,
            )
            
        except requests.exceptions.RequestException as e:
            duration = time.time() - start_time
            self._update_api_stats('openreview', False, duration)
            
            # Check if it's a rate limiting error
            if hasattr(e, 'response') and e.response is not None:
                if e.response.status_code in [429, 503]:
                    failure_type = 'throttled'
                elif e.response.status_code >= 500:
                    failure_type = 'server_error'
                else:
                    failure_type = 'other'
            else:
                failure_type = 'other'
            
            logger.debug(f"Enhanced Hybrid: OpenReview search failed in {duration:.2f}s: {type(e).__name__}: {e}")
            return None, [], None, False, failure_type, self._format_failure_detail(
                'openreview',
                failure_type,
                str(e) or None,
            )
            
        except Exception as e:
            duration = time.time() - start_time
            self._update_api_stats('openreview', False, duration)
            failure_type = 'other'
            logger.debug(f"Enhanced Hybrid: OpenReview search error in {duration:.2f}s: {type(e).__name__}: {e}")
            return None, [], None, False, failure_type, self._format_failure_detail(
                'openreview',
                failure_type,
                str(e) or None,
            )
    
    def get_performance_stats(self) -> Dict[str, Any]:
        """
        Get performance statistics for all APIs
        
        Returns:
            Dictionary with performance statistics
        """
        stats = {}
        for api_name, api_stats in self.api_stats.items():
            total_calls = api_stats['success'] + api_stats['failure']
            if total_calls > 0:
                success_rate = api_stats['success'] / total_calls
                stats[api_name] = {
                    'success_rate': success_rate,
                    'total_calls': total_calls,
                    'avg_time': api_stats['avg_time'],
                    'success_count': api_stats['success'],
                    'failure_count': api_stats['failure']
                }
            else:
                stats[api_name] = {
                    'success_rate': 0,
                    'total_calls': 0,
                    'avg_time': 0,
                    'success_count': 0,
                    'failure_count': 0
                }
        return stats

    def get_orchestrator_stats(self) -> Dict[str, int]:
        """Return orchestrator-level (cross-API) observability counters.

        Distinct from ``get_performance_stats`` (which is per-API). These
        counters describe the behavior of the fan-out orchestration itself:

        ``fanout_cancelled_count``
            Number of fan-out orchestration calls that **early-returned**
            before waiting on every submitted future. Counts the event,
            not the per-future cancel-success outcome — Python's
            ``Future.cancel()`` returns False for any future that has
            already started executing (which is virtually always the case
            once the as_completed loop has yielded its first winner), so
            counting cancel-successes produced a misleading "always zero"
            metric even when early-exit was firing. Two call sites
            increment this counter: I9's SS-confirmed-arxiv-ID fast path
            in ``_verify_arxiv_parallel``, and the 5-way fan-out winner
            short-circuit in ``_verify_non_arxiv_parallel``.

        ``identity_rejected_count``
            Number of complete-data candidates rejected by the
            IdentityResolver gate. Two call sites: the SS-first happy
            path's I2 gate, and the fan-out loop's per-completion gate.
            Higher values mean the gate is doing real work catching
            wrong-paper matches that ``_is_data_complete`` would otherwise
            let through.

        Both counters are accumulated across all ``verify_reference`` calls
        and are safe to read concurrently (lock-guarded snapshot).
        """
        with self._api_time_lock:
            return {
                'fanout_cancelled_count': self._fanout_cancelled_count,
                'identity_rejected_count': self._identity_rejected_count,
                'api_retry_sleep_seconds': self._api_retry_sleep_time,
            }

    def get_api_timing_breakdown(self) -> Dict[str, Dict[str, float]]:
        """Return per-API accumulated wall-clock + semaphore-wait time.

        The verify path already maintains ``_api_total_time`` and
        ``_api_sem_wait_time`` as lock-guarded dicts (one entry per
        checker key plus any local DB keys discovered at construction).
        Surface them as a snapshot so callers — primarily the benchmark
        harness — can show *which* API consumed the wall-clock budget
        without rereading per-ref attempted_sources data.

        Returns:
            {api_name: {'total_seconds': float, 'sem_wait_seconds': float}}

            ``total_seconds`` is the cumulative wall-clock spent inside
            ``_try_api`` for the API across all ``verify_reference``
            calls (network + processing + per-call retries inside the
            checker, but NOT the orchestrator-level Phase 2 retry sleep
            — that's the global ``api_retry_sleep_seconds`` field on
            ``get_orchestrator_stats``).

            ``sem_wait_seconds`` is the cumulative time spent waiting
            on the per-API semaphore. In single-ref interactive mode
            this stays at zero; in bulk concurrent mode it surfaces
            when API contention is the bottleneck.
        """
        with self._api_time_lock:
            return {
                api: {
                    'total_seconds': self._api_total_time.get(api, 0.0),
                    'sem_wait_seconds': self._api_sem_wait_time.get(api, 0.0),
                }
                for api in self._api_total_time
            }

    def log_performance_summary(self):
        """Log a summary of API performance statistics (only if debug mode is enabled)"""
        if not self.debug_mode:
            return
            
        stats = self.get_performance_stats()
        logger.info("Enhanced Hybrid API Performance Summary:")
        for api_name, api_stats in stats.items():
            if api_stats['total_calls'] > 0:
                logger.info(f"  {api_name}: {api_stats['success_rate']:.2%} success rate, "
                           f"{api_stats['total_calls']} calls, {api_stats['avg_time']:.2f}s avg")
            else:
                logger.info(f"  {api_name}: not used")
    
    def normalize_paper_title(self, title: str) -> str:
        """
        Normalize paper title for comparison (delegates to Semantic Scholar checker)
        """
        if self.semantic_scholar:
            return self.semantic_scholar.normalize_paper_title(title)
        else:
            # Use the centralized normalization function from text_utils
            from refchecker.utils.text_utils import normalize_paper_title as normalize_title
            return normalize_title(title)
