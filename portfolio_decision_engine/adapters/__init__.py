"""Adapters layer — impure. Implements the ports the domain declares.

Per TECH_SPEC.md §3.2, the domain declares ports (e.g. PriceProvider) and
adapters supply them, so the entire test suite and demo paths can run
against frozen fixtures with zero network access.
"""
