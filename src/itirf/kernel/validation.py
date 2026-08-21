from itirf.contracts import ConversionStatus, ExtractedIntent, StructuredIntent
from itirf.ports.errors import MalformedProviderOutputError


def validate_input(text: str) -> None:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("intent text must not be empty")


def validate_extraction(extracted: ExtractedIntent) -> None:
    if not isinstance(extracted, ExtractedIntent):
        raise MalformedProviderOutputError("provider must return ExtractedIntent")


def validate_output(result: StructuredIntent) -> None:
    eligible = result.conversion_status in {
        ConversionStatus.PASSED,
        ConversionStatus.PASSED_WITH_WARNING,
    }
    if result.ready_for_rag_retrieval != eligible:
        raise ValueError("RAG eligibility is inconsistent with conversion status")
    expected_review = result.conversion_status == ConversionStatus.NEEDS_HUMAN_REVIEW
    if result.human_review_required != expected_review:
        raise ValueError("review requirement is inconsistent with conversion status")
    if result.phase2_handoff is None:
        raise ValueError("Phase 2 handoff contract is required")
    if result.phase2_handoff.eligible != result.ready_for_rag_retrieval:
        raise ValueError("Phase 2 handoff eligibility is inconsistent")