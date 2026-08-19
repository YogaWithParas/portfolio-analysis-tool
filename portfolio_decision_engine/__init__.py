"""Portfolio Decision Engine.

Package root. See TECH_SPEC.md §3.1 for the layering this package
implements: domain/ and pipeline/ are pure (no web framework, no
market-data library); adapters/, api/, web/ and config/ depend on
them, never the other way round.
"""
