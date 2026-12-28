"""Validate AstrBot embedding and ranking results before charging a successful call."""

from __future__ import annotations

import math
import sys
from typing import Any, Never

from .clean_output import ModelFailure


def _finite(value: Any) -> bool:
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


class SemanticOutput:
    """Keep repeated format failures local to one search or dashboard trial."""

    def __init__(self) -> None:
        self._seen: set[tuple[str, str]] = set()

    def reject(self, provider: str, issue: str) -> Never:
        """Stop repeating a broken provider contract without suppressing its alternative."""
        key = (provider, issue)
        failure = ModelFailure("empty" if issue == "empty" else "format")
        failure.retryable = key not in self._seen
        self._seen.add(key)
        raise failure

    def embeddings(self, provider: str, result: Any, expected: int) -> list[list[float]]:
        """Return unit vectors only when every requested text has a valid embedding.

        Args:
            provider: Identifier of the model used for this attempt.
            result: Response from AstrBot's embedding provider.
            expected: Number of texts supplied to the provider.

        Returns:
            Independent normalized rows, safe for cosine scoring and caching.

        Raises:
            ModelFailure: A row is missing, has a different width, or cannot be normalized.
        """
        if result is None or (isinstance(result, (list, tuple)) and not result):
            self.reject(provider, "empty")
        if not isinstance(result, (list, tuple)) or len(result) != expected:
            self.reject(provider, "batch")
        vectors = []
        for row in result:
            if (
                not isinstance(row, (list, tuple))
                or not row
                or (vectors and len(row) != len(vectors[0]))
                or not all(_finite(x) for x in row)
            ):
                self.reject(provider, "vector")
            norm = math.hypot(*row)
            if not norm:
                self.reject(provider, "zero")
            # Extreme magnitudes need rescaling to avoid zero or infinite norms.
            if not math.isfinite(norm) or norm < sys.float_info.min:
                scale = max(map(abs, row))
                row = [x / scale for x in row]
                norm = math.hypot(*row)
            vectors.append([x / norm for x in row])
        return vectors

    def ranking(self, provider: str, result: Any, candidates: int) -> None:
        """Require distinct AstrBot ranking indices with finite relevance scores.

        Args:
            provider: Identifier of the model used for this attempt.
            result: Sequence of AstrBot reranking results.
            candidates: Number of documents supplied to the provider.

        Raises:
            ModelFailure: A ranking entry is missing, duplicated, malformed or out of bounds.
        """
        if result is None or (isinstance(result, (list, tuple)) and not result):
            self.reject(provider, "empty")
        if not isinstance(result, (list, tuple)) or len(result) > candidates:
            self.reject(provider, "ranking")
        seen = set()
        for item in result:
            index = getattr(item, "index", None)
            if (
                type(index) is not int
                or not 0 <= index < candidates
                or index in seen
                or not _finite(getattr(item, "relevance_score", None))
            ):
                self.reject(provider, "rank")
            seen.add(index)
