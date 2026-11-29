"""Recommendation entry point. v0 (slow_times, old weights, same-industry exclusion) was
superseded by v1.2 (D-68); the implementation lives in recommendation_v12."""

from app.domain.recommendation_v12 import recommend

__all__ = ["recommend"]
