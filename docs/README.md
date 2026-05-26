# RefChecker Docs

Canonical project documentation lives in this directory.

> **Fork notice:** this fork disables every LLM call in the verification path.
> See [`no-llm-stance.md`](no-llm-stance.md) for the architectural diff and the
> sections below that are inert in this fork.

## Guides

- [No-LLM stance](no-llm-stance.md) — **fork-specific**: what was disabled, why, where the dead code lives, how to re-enable downstream
- [Web UI Guide](web-ui.md) — setup, runtime modes, API-backed and local database configuration, API surface, and troubleshooting
- [Testing Guide](testing.md) — suite structure, recommended pytest commands, markers, and debugging workflow
- [Dead code audit (wrapper.py)](dead-code-audit-wrapper.md) — Codex-generated inventory of LLM code paths kept inert for upstream merge safety
- [WCAG AA contrast audit](contrast-audit.md) — `scripts/check_contrast.py` snapshot of design-token WCAG conformance
- [Silent failure audit](silent-failure-audit.md) — review of swallowed errors / unsafe fallbacks across core paths *(generated on demand)*

## Extraction Modes

**Fork status:** LLM extraction is disabled. Bibliographies and PDFs are parsed via BibTeX-format extraction and GROBID only. The bullet list below is preserved verbatim from upstream documentation and applies to `markrussinovich/refchecker` upstream, not this fork.

- LLM extraction is generally the most accurate option for complex bibliographies and PDFs. *(Upstream — disabled in this fork.)*
- When no extraction LLM is configured, PDF extraction can fall back to GROBID. *(Active in this fork — GROBID is now the only PDF path.)*
- Hallucination checks use a separate hallucination-capable LLM selection when configured, and require OpenAI, Anthropic, Google, or Azure for live web search. *(Upstream — disabled in this fork; hallucination judgement is database-only.)*
- Deep hallucination checks can re-verify a reference against LLM-found title, authors, year, and link when the LLM finds a more likely match than the first database result. *(Upstream — disabled in this fork.)*

The top-level [README.md](../README.md) stays focused on installation, quick start, and core capabilities. Use the guides in this folder for operational detail.
