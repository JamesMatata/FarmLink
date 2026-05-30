"""Backward-compatible re-exports — discovery logic lives in core.discover."""

from core.discover import parse_investor_intent, query_matched_assets

__all__ = ["parse_investor_intent", "query_matched_assets"]
