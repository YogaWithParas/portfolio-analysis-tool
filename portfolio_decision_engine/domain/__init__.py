"""Domain layer — pure. No I/O, no framework, no network.

Fully unit-testable per TECH_SPEC.md §3.1. Modules here must never
import a web framework or a market-data library; that boundary is
enforced by an automated import-boundary test (ticket 0.5, AC-10).
"""
