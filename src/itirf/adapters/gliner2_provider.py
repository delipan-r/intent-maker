from __future__ import annotations

from importlib import import_module
from threading import Lock
from typing import Any, Mapping, Protocol

from itirf.adapters.provider_json import extracted_intent_from_mapping
from itirf.contracts import ExtractedIntent, IntentMode
from itirf.ports import (
    MalformedProviderOutputError,
    ProviderCapabilities,
    ProviderUnavailableError,
)


class StructuredExtractor(Protocol):
    def extract(self, text: str, schema: Mapping[str, Any]) -> Mapping[str, Any]: ...


class _GLiNER2Extractor:
    def __init__(self, model_name: str) -> None:
        try:
            module = import_module("gliner2")
            model_class = getattr(module, "GLiNER2")
            self._model = model_class.from_pretrained(model_name)
        except Exception as error:
            raise ProviderUnavailableError(
                f"GLiNER2 provider could not load model {model_name!r}: {error}"
            ) from error

    def extract(self, text: str, schema: Mapping[str, Any]) -> Mapping[str, Any]:
        try:
            result = self._model.extract_json(text, schema, include_confidence=True)
        except Exception as error:
            raise ProviderUnavailableError(f"GLiNER2 extraction failed: {error}") from error
        if not isinstance(result, Mapping):
            raise MalformedProviderOutputError("GLiNER2 output must be a mapping")
        intents = result.get("intent")
        if not isinstance(intents, list) or not intents or not isinstance(intents[0], Mapping):
            raise MalformedProviderOutputError(
                "GLiNER2 output must contain at least one structured intent"
            )
        payload: dict[str, Any] = {}
        confidences: list[float] = []
        field_confidences: dict[str, float] = {}
        for field in (
            "intent_mode",
            "proposed_domain",
            "proposed_journey",
            "business_action",
            "business_object",
        ):
            value = intents[0].get(field)
            if isinstance(value, Mapping):
                payload[field] = value.get("text")
                confidence = value.get("confidence")
                if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
                    confidences.append(float(confidence))
                    field_confidences[field] = float(confidence)
            else:
                payload[field] = value
        payload["confidence"] = min(confidences) if confidences else 0.5
        payload["domain_confidence"] = field_confidences.get("proposed_domain")
        payload["journey_confidence"] = field_confidences.get("proposed_journey")
        return payload


class GLiNER2Provider:
    name = "gliner2"
    version = "1.0.0"
    capabilities = ProviderCapabilities(
        name=name,
        version=version,
        supported_modes=frozenset(IntentMode),
        supported_languages=frozenset({"en"}),
        confidence_semantics="model_reported_probability",
    )
    _schema = {
        "intent": [
            "intent_mode::[HIGH_LEVEL_JOURNEY|DETAILED_PROCEDURAL|MIXED]::str::Intent detail level",
            "business_action::str::Primary requested business action",
            "business_object::str::Primary object acted upon",
        ]
    }

    def __init__(
        self,
        model_name: str = "fastino/gliner2-base-v1",
        extractor: StructuredExtractor | None = None,
        allowed_actions: tuple[str, ...] = (),
        allowed_objects: tuple[str, ...] = (),
        allowed_domains: tuple[str, ...] = (),
        allowed_journeys: tuple[str, ...] = (),
        ontology_context: str = "",
        ontology: tuple[Mapping[str, Any], ...] = (),
    ) -> None:
        self._model_name = model_name
        self._extractor = extractor
        self._extractor_lock = Lock()
        self._allowed_actions = self._normalize_choices(allowed_actions, "action")
        self._allowed_objects = self._normalize_choices(allowed_objects, "object")
        self._allowed_domains = self._normalize_choices(allowed_domains, "domain")
        self._allowed_journeys = self._normalize_choices(allowed_journeys, "journey")
        self._ontology = self._normalize_ontology(ontology)
        context = ontology_context.strip()
        self._extraction_schema = {
            "intent": [
                self._schema["intent"][0],
                self._field_schema(
                    "proposed_domain",
                    self._allowed_domains,
                    self._description("Configured business domain", context),
                ),
                self._field_schema(
                    "proposed_journey",
                    self._allowed_journeys,
                    self._description("Configured business journey", context),
                ),
                self._field_schema(
                    "business_action",
                    self._allowed_actions,
                    "Configured business action",
                ),
                self._field_schema(
                    "business_object",
                    self._allowed_objects,
                    "Configured business object",
                ),
            ]
        }

    def extract(self, text: str) -> ExtractedIntent:
        extractor = self._extractor
        if extractor is None:
            with self._extractor_lock:
                extractor = self._extractor
                if extractor is None:
                    extractor = _GLiNER2Extractor(self._model_name)
                    self._extractor = extractor
        payload = self._extract_with_ontology(extractor, text)
        self._validate_allowed_value(
            payload.get("business_action"), self._allowed_actions, "business_action"
        )
        self._validate_allowed_value(
            payload.get("business_object"), self._allowed_objects, "business_object"
        )
        self._validate_allowed_value(
            payload.get("proposed_domain"), self._allowed_domains, "proposed_domain"
        )
        self._validate_allowed_value(
            payload.get("proposed_journey"), self._allowed_journeys, "proposed_journey"
        )
        return extracted_intent_from_mapping(payload, text)

    def _extract_with_ontology(
        self, extractor: StructuredExtractor, text: str
    ) -> Mapping[str, Any]:
        if not self._ontology:
            return extractor.extract(text, self._extraction_schema)
        domain_context = " ".join(
            f"{identifier}: {item['description']}"
            for identifier, item in self._ontology.items()
        )
        domain_schema = {
            "intent": [
                self._schema["intent"][0],
                self._field_schema(
                    "proposed_domain",
                    tuple(self._ontology),
                    self._description("Configured business domain", domain_context),
                ),
            ]
        }
        domain_payload = dict(extractor.extract(text, domain_schema))
        selected_domain = domain_payload.get("proposed_domain")
        self._validate_allowed_value(
            selected_domain, tuple(self._ontology), "proposed_domain"
        )
        if selected_domain is None:
            return domain_payload
        selected = self._ontology[selected_domain]
        domain_confidence = domain_payload.get("domain_confidence")
        detail_schema = {
            "intent": [
                self._schema["intent"][0],
                self._field_schema(
                    "proposed_domain", (selected_domain,), "Selected business domain"
                ),
                self._field_schema(
                    "proposed_journey",
                    selected["journeys"],
                    self._description("Configured business journey", selected["context"]),
                ),
                self._field_schema(
                    "business_action", selected["actions"], "Configured business action"
                ),
                self._field_schema(
                    "business_object", selected["objects"], "Configured business object"
                ),
            ]
        }
        payload = dict(extractor.extract(text, detail_schema))
        payload["proposed_domain"] = selected_domain
        payload["domain_confidence"] = domain_confidence
        if domain_confidence is not None and payload.get("confidence") is not None:
            payload["confidence"] = min(domain_confidence, payload["confidence"])
        return payload

    @staticmethod
    def _normalize_choices(values: tuple[str, ...], label: str) -> tuple[str, ...]:
        normalized = tuple(dict.fromkeys(value.strip() for value in values))
        if any(not value for value in normalized):
            raise ValueError(f"allowed {label} values must not be empty")
        return normalized

    @classmethod
    def _normalize_ontology(
        cls, values: tuple[Mapping[str, Any], ...]
    ) -> dict[str, dict[str, Any]]:
        ontology: dict[str, dict[str, Any]] = {}
        for item in values:
            identifier = str(item.get("domain", "")).strip()
            if not identifier or identifier in ontology:
                raise ValueError("ontology domains must be non-empty and unique")
            journeys = cls._normalize_choices(
                tuple(str(value) for value in item.get("journeys", ())), "journey"
            )
            actions = cls._normalize_choices(
                tuple(str(value) for value in item.get("actions", ())), "action"
            )
            objects = cls._normalize_choices(
                tuple(str(value) for value in item.get("objects", ())), "object"
            )
            if not journeys or not actions or not objects:
                raise ValueError("each ontology domain requires journeys, actions, and objects")
            ontology[identifier] = {
                "description": str(item.get("description", "")),
                "journeys": journeys,
                "actions": actions,
                "objects": objects,
                "context": str(item.get("context", "")),
            }
        return ontology

    @staticmethod
    def _field_schema(field: str, values: tuple[str, ...], description: str) -> str:
        choices = f"::[{'|'.join(values)}]" if values else ""
        return f"{field}{choices}::str::{description}"

    @staticmethod
    def _description(label: str, context: str) -> str:
        return f"{label}. {context}" if context else label

    @staticmethod
    def _validate_allowed_value(
        value: Any, allowed: tuple[str, ...], field: str
    ) -> None:
        if value is not None and allowed and value not in allowed:
            raise MalformedProviderOutputError(
                f"GLiNER2 returned out-of-ontology {field} value {value!r}"
            )