from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from itirf.contracts import IntentMode, IntentStep


@dataclass(frozen=True)
class EntityDefinition:
    name: str
    entity_type: str = "string"
    description: str = ""

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.entity_type.strip():
            raise ValueError("entity name and type are required")


@dataclass(frozen=True)
class DomainFixture:
    text: str
    expected_journey: str
    business_action: str
    business_object: str
    intent_mode: IntentMode = IntentMode.HIGH_LEVEL_JOURNEY

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.text,
                self.expected_journey,
                self.business_action,
                self.business_object,
            )
        ):
            raise ValueError("domain fixture fields are required")


@dataclass(frozen=True)
class JourneyDefinition:
    identifier: str
    action: str
    business_object: str
    steps: tuple[IntentStep, ...]
    required_entities: tuple[str, ...] = ()
    optional_entities: tuple[str, ...] = ()
    template_id: str = ""
    priority: int = 0
    description: str = ""
    examples: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.identifier or not self.action or not self.business_object:
            raise ValueError("journey identifier, action, and business object are required")
        if not self.steps:
            raise ValueError("journey must define at least one step")
        if any(not entity.strip() for entity in self.required_entities + self.optional_entities):
            raise ValueError("journey entity names must not be empty")
        if set(self.required_entities) & set(self.optional_entities):
            raise ValueError("journey entities cannot be both required and optional")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("journey priority must be an integer")
        if any(not example.strip() for example in self.examples):
            raise ValueError("journey examples must not be empty")


@dataclass(frozen=True)
class DomainPack:
    identifier: str
    version: str
    vocabulary: Mapping[str, int]
    journeys: tuple[JourneyDefinition, ...]
    action_aliases: Mapping[str, tuple[str, float]] = field(default_factory=dict)
    content_digest: str = ""
    contract_version: str = "1.5.0"
    priority: int = 0
    phrases: Mapping[str, int] = field(default_factory=dict)
    entity_definitions: Mapping[str, EntityDefinition] = field(default_factory=dict)
    fixtures: tuple[DomainFixture, ...] = ()
    description: str = ""
    object_aliases: Mapping[str, tuple[str, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.identifier or not self.version:
            raise ValueError("domain-pack identifier and version are required")
        if not self.vocabulary:
            raise ValueError("domain pack must define vocabulary")
        if any(not term or weight <= 0 for term, weight in self.vocabulary.items()):
            raise ValueError("vocabulary terms require positive weights")
        if any(not term or weight <= 0 for term, weight in self.phrases.items()):
            raise ValueError("phrases require positive weights")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("domain priority must be an integer")

        journey_ids = [journey.identifier for journey in self.journeys]
        if len(journey_ids) != len(set(journey_ids)):
            raise ValueError("journey identifiers must be unique")

        actions = {journey.action for journey in self.journeys}
        if any(
            not phrase
            or action not in actions
            or not 0.0 <= confidence <= 1.0
            for phrase, (action, confidence) in self.action_aliases.items()
        ):
            raise ValueError("action aliases must target a journey with valid confidence")
        objects = {journey.business_object for journey in self.journeys}
        if any(
            not phrase
            or business_object not in objects
            or not 0.0 <= confidence <= 1.0
            for phrase, (business_object, confidence) in self.object_aliases.items()
        ):
            raise ValueError("object aliases must target a journey with valid confidence")

        if self.entity_definitions:
            entity_names = set(self.entity_definitions)
            for journey in self.journeys:
                unknown_entities = (
                    set(journey.required_entities) | set(journey.optional_entities)
                ) - entity_names
                if unknown_entities:
                    raise ValueError(
                        f"journey {journey.identifier!r} references unknown entities: "
                        f"{', '.join(sorted(unknown_entities))}"
                    )
        journey_ids = {journey.identifier for journey in self.journeys}
        if any(fixture.expected_journey not in journey_ids for fixture in self.fixtures):
            raise ValueError("domain fixture references an unknown journey")
        journeys_by_id = {journey.identifier: journey for journey in self.journeys}
        for fixture in self.fixtures:
            journey = journeys_by_id[fixture.expected_journey]
            if (
                fixture.business_action != journey.action
                or fixture.business_object != journey.business_object
            ):
                raise ValueError(
                    f"domain fixture for {fixture.expected_journey!r} does not match "
                    "the journey action/object signature"
                )

        normalized_vocabulary = {
            term.casefold(): weight for term, weight in self.vocabulary.items()
        }
        normalized_aliases = {
            phrase.casefold(): value for phrase, value in self.action_aliases.items()
        }
        normalized_object_aliases = {
            phrase.casefold(): value for phrase, value in self.object_aliases.items()
        }
        normalized_phrases = {
            phrase.casefold(): weight for phrase, weight in self.phrases.items()
        }
        normalized_entities = {
            name.casefold(): definition
            for name, definition in self.entity_definitions.items()
        }
        object.__setattr__(
            self, "vocabulary", MappingProxyType(normalized_vocabulary)
        )
        object.__setattr__(
            self, "action_aliases", MappingProxyType(normalized_aliases)
        )
        object.__setattr__(
            self, "object_aliases", MappingProxyType(normalized_object_aliases)
        )
        object.__setattr__(self, "phrases", MappingProxyType(normalized_phrases))
        object.__setattr__(
            self, "entity_definitions", MappingProxyType(normalized_entities)
        )

