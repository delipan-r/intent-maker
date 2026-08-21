from __future__ import annotations

from typing import Protocol

from itirf.contracts import ReviewCase, ReviewStatus


class ReviewConflictError(RuntimeError):
    pass


class ReviewRepository(Protocol):
    def create(self, case: ReviewCase) -> None: ...

    def get(self, identifier: str) -> ReviewCase: ...

    def list(self, status: ReviewStatus | None = None) -> tuple[ReviewCase, ...]: ...

    def save(self, case: ReviewCase, expected_revision: int) -> None: ...