from __future__ import annotations

from dataclasses import replace

from itirf.contracts import PackDraft, PackDraftStatus


_ALLOWED_TRANSITIONS: dict[PackDraftStatus, frozenset[PackDraftStatus]] = {
    PackDraftStatus.CREATED: frozenset({PackDraftStatus.INGESTED, PackDraftStatus.REJECTED}),
    PackDraftStatus.INGESTED: frozenset({PackDraftStatus.EXTRACTED, PackDraftStatus.CHANGES_REQUIRED, PackDraftStatus.REJECTED}),
    PackDraftStatus.EXTRACTED: frozenset({PackDraftStatus.IN_REVIEW, PackDraftStatus.CHANGES_REQUIRED, PackDraftStatus.REJECTED}),
    PackDraftStatus.IN_REVIEW: frozenset({PackDraftStatus.FIRST_APPROVED, PackDraftStatus.CHANGES_REQUIRED, PackDraftStatus.REJECTED}),
    PackDraftStatus.FIRST_APPROVED: frozenset({PackDraftStatus.SECOND_APPROVED, PackDraftStatus.CHANGES_REQUIRED, PackDraftStatus.REJECTED}),
    PackDraftStatus.SECOND_APPROVED: frozenset({PackDraftStatus.VALIDATED, PackDraftStatus.CHANGES_REQUIRED, PackDraftStatus.REJECTED}),
    PackDraftStatus.VALIDATED: frozenset({PackDraftStatus.PUBLISHED, PackDraftStatus.CHANGES_REQUIRED, PackDraftStatus.REJECTED}),
    PackDraftStatus.CHANGES_REQUIRED: frozenset({PackDraftStatus.IN_REVIEW, PackDraftStatus.REJECTED}),
    PackDraftStatus.PUBLISHED: frozenset(),
    PackDraftStatus.REJECTED: frozenset(),
}


def transition_pack_draft(
    draft: PackDraft,
    target: PackDraftStatus,
    *,
    content_digest: str | None = None,
) -> PackDraft:
    if target not in _ALLOWED_TRANSITIONS[draft.status]:
        raise ValueError(
            f"invalid pack draft transition: {draft.status.value} -> {target.value}"
        )
    revision = draft.revision
    digest = draft.content_digest
    returning_to_review = (
        draft.status == PackDraftStatus.CHANGES_REQUIRED
        and target == PackDraftStatus.IN_REVIEW
    )
    if returning_to_review:
        if content_digest is None or content_digest == draft.content_digest:
            raise ValueError("returning to review requires a new content digest")
        revision += 1
        digest = content_digest
    elif content_digest is not None:
        raise ValueError("draft content may change only when returning to review")
    return replace(draft, revision=revision, status=target, content_digest=digest)