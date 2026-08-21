from itirf.contracts import EvidenceReference, ExtractedIntent, IntentMode, IntentStep
from itirf.domain import DomainPack
from itirf.kernel.normalization import normalize_step


def expand_journey(
    journey_identifier: str | None, domain_pack: DomainPack | None
) -> tuple[IntentStep, ...]:
    if domain_pack is None:
        return ()
    for journey in domain_pack.journeys:
        if journey.identifier == journey_identifier:
            return tuple(
                IntentStep(
                    step.intent,
                    step.target,
                    "template",
                    (
                        EvidenceReference(
                            "journey_template", journey.identifier, step.intent
                        ),
                    ),
                )
                for step in journey.steps
            )
    return ()


def resolve_steps(
    extracted: ExtractedIntent,
    journey_identifier: str | None,
    domain_pack: DomainPack | None,
) -> tuple[IntentStep, ...]:
    provided = tuple(
        IntentStep("provided_step", step, "provider") for step in extracted.steps
    )
    if extracted.intent_mode == IntentMode.DETAILED_PROCEDURAL:
        return provided
    generated = expand_journey(journey_identifier, domain_pack)
    if extracted.intent_mode == IntentMode.HIGH_LEVEL_JOURNEY:
        return generated
    provided_keys = {normalize_step(step.target or step.intent) for step in provided}
    merged = list(provided)
    for step in generated:
        generated_key = normalize_step(f"{step.intent} {step.target or ''}")
        comparable_key = normalize_step(step.target or step.intent)
        if generated_key not in provided_keys and comparable_key not in provided_keys:
            merged.append(step)
    return tuple(merged)