"""
RefChecker - Academic Paper Reference Validation Tool

A comprehensive tool for validating reference accuracy in academic papers.
"""

# Auto-load .env so SEMANTIC_SCHOLAR_API_KEY (and other secrets) take effect
# without requiring users to export them in their shell. dotenv is an
# optional dependency — if it's missing we simply skip loading and rely on
# the real process environment.
try:
    from dotenv import load_dotenv as _load_dotenv
    _load_dotenv()
except ImportError:
    pass

__version__ = "1.2.1"
__author__ = "RefChecker Team"
__email__ = "markrussinovich@hotmail.com"

from .core.refchecker import ArxivReferenceChecker

__all__ = ["ArxivReferenceChecker"]