from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from itirf.contracts import IntentMode, IntentStep
from itirf.domain import (
    DomainFixture,
    DomainPack,
    EntityDefinition,
    JourneyDefinition,
)
from itirf.policy import DecisionPolicy


SUPPORTED_CONTRACT_VERSIONS = frozenset({"1.5.0", "1.6.0"})
SUPPORTED_FRAMEWORK_MANIFEST_VERSIONS = frozenset({"1.0.0"})


class _DuplicateKeyError(ValueError):
    pass


class PackCompileError(ValueError):
    def __init__(self, path: Path, message: str) -> None:
        self.path = path
        self.message = message
        super().__init__(f"{path}: {message}")


def _load_json(path: Path) -> Any:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value: dict[str, Any] = {}
        for key, item in pairs:
            if key in value:
                raise _DuplicateKeyError(f"duplicate JSON key {key!r}")
            value[key] = item
        return value

    try:
        with path.open(encoding="utf-8") as source:
            return json.load(source, object_pairs_hook=unique_object)
    except FileNotFoundError as error:
        raise PackCompileError(path, "required file is missing") from error
    except json.JSONDecodeError as error:
        raise PackCompileError(
            path, f"invalid JSON at line {error.lineno}, column {error.colno}"
        ) from error
    except _DuplicateKeyError as error:
        raise PackCompileError(path, str(error)) from error


def _load_optional_json(path: Path, default: Any) -> Any:
    return _load_json(path) if path.exists() else default


def _require_mapping(value: Any, path: Path) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(
        isinstance(key, str) for key in value
    ):
        raise PackCompileError(path, "expected a JSON object")
    return value


def _require_string(value: Any, path: Path, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PackCompileError(path, f"{field} must be a non-empty string")
    return value


def _require_list(value: Any, path: Path, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise PackCompileError(path, f"{field} must be an array")
    return value


def _string_list(value: Any, path: Path, field: str) -> tuple[str, ...]:
    return tuple(
        _require_string(item, path, f"{field}[{index}]")
        for index, item in enumerate(_require_list(value, path, field))
    )


def _reject_unknown(
    value: dict[str, Any], allowed: set[str], path: Path, context: str
) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise PackCompileError(
            path, f"unknown {context} fields: {', '.join(unknown)}"
        )


def _weights(value: dict[str, Any], path: Path, label: str) -> dict[str, int]:
    result: dict[str, int] = {}
    normalized: set[str] = set()
    for term, weight in value.items():
        folded = term.strip().casefold()
        if not folded or folded in normalized:
            raise PackCompileError(path, f"duplicate or empty {label} term {term!r}")
        if (
            not isinstance(weight, int)
            or isinstance(weight, bool)
            or weight <= 0
        ):
            raise PackCompileError(
                path, f"{label} weight for {term!r} must be a positive integer"
            )
        normalized.add(folded)
        result[term] = weight
    return result


def _digest(value: Any) -> str:
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_domain_pack(directory: str | Path) -> DomainPack:
    pack_directory = Path(directory)
    manifest_path = pack_directory / "manifest.json"
    vocabulary_path = pack_directory / "vocabulary.json"
    journeys_path = pack_directory / "business_journeys.json"
    templates_path = pack_directory / "step_templates.json"
    phrases_path = pack_directory / "phrases.json"
    entities_path = pack_directory / "entities.json"
    fixtures_path = pack_directory / "fixtures.json"

    manifest = _require_mapping(_load_json(manifest_path), manifest_path)
    vocabulary_data = _require_mapping(_load_json(vocabulary_path), vocabulary_path)
    journeys_data = _load_json(journeys_path)
    templates_data = _require_mapping(_load_json(templates_path), templates_path)
    phrases_data = _require_mapping(
        _load_optional_json(phrases_path, {}), phrases_path
    )
    entities_data = _load_optional_json(entities_path, [])
    fixtures_data = _load_optional_json(fixtures_path, [])

    _reject_unknown(
        manifest,
        {
            "identifier", "version", "contract_version", "priority",
            "description", "action_aliases", "object_aliases",
        },
        manifest_path,
        "manifest",
    )

    identifier = _require_string(manifest.get("identifier"), manifest_path, "identifier")
    version = _require_string(manifest.get("version"), manifest_path, "version")
    contract_version = _require_string(
        manifest.get("contract_version", "1.5.0"),
        manifest_path,
        "contract_version",
    )
    if contract_version not in SUPPORTED_CONTRACT_VERSIONS:
        raise PackCompileError(
            manifest_path, f"unsupported contract version {contract_version!r}"
        )
    priority = manifest.get("priority", 0)
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise PackCompileError(manifest_path, "priority must be an integer")
    description = str(manifest.get("description", ""))

    vocabulary = _weights(vocabulary_data, vocabulary_path, "vocabulary")
    phrases = _weights(phrases_data, phrases_path, "phrase")

    entity_definitions: dict[str, EntityDefinition] = {}
    for index, raw_entity in enumerate(
        _require_list(entities_data, entities_path, "entities")
    ):
        entity = _require_mapping(raw_entity, entities_path / f"[{index}]")
        _reject_unknown(
            entity, {"name", "type", "description"}, entities_path, "entity"
        )
        name = _require_string(entity.get("name"), entities_path, f"[{index}].name")
        key = name.casefold()
        if key in entity_definitions:
            raise PackCompileError(entities_path, f"duplicate entity {name!r}")
        entity_definitions[key] = EntityDefinition(
            name,
            _require_string(
                entity.get("type", "string"), entities_path, f"[{index}].type"
            ),
            str(entity.get("description", "")),
        )

    templates: dict[str, tuple[IntentStep, ...]] = {}

    def compile_template(template_id: str, stack: tuple[str, ...] = ()) -> tuple[IntentStep, ...]:
        if template_id in templates:
            return templates[template_id]
        if template_id in stack:
            cycle = " -> ".join(stack + (template_id,))
            raise PackCompileError(templates_path, f"circular template reference: {cycle}")
        if template_id not in templates_data:
            raise PackCompileError(
                templates_path, f"missing template {template_id!r}"
            )
        raw_steps = _require_list(
            templates_data[template_id], templates_path, f"template {template_id!r}"
        )
        if not raw_steps:
            raise PackCompileError(
                templates_path, f"template {template_id!r} must contain steps"
            )
        steps: list[IntentStep] = []
        for index, raw_step in enumerate(raw_steps):
            step = _require_mapping(raw_step, templates_path / f"{template_id}[{index}]")
            if "include" in step:
                _reject_unknown(step, {"include"}, templates_path, "template include")
                included = _require_string(
                    step.get("include"), templates_path, f"{template_id}[{index}].include"
                )
                steps.extend(compile_template(included, stack + (template_id,)))
                continue
            _reject_unknown(step, {"intent", "target"}, templates_path, "step")
            intent = _require_string(
                step.get("intent"), templates_path, f"{template_id}[{index}].intent"
            )
            target = step.get("target")
            if target is not None and not isinstance(target, str):
                raise PackCompileError(
                    templates_path, f"{template_id}[{index}].target must be a string"
                )
            steps.append(IntentStep(intent, target))
        templates[template_id] = tuple(steps)
        return templates[template_id]

    if not isinstance(journeys_data, list) or not journeys_data:
        raise PackCompileError(journeys_path, "expected a non-empty journey array")
    journeys = []
    journey_ids: set[str] = set()
    signature_priorities: set[tuple[str, str, int]] = set()
    referenced_templates: set[str] = set()
    for index, raw_journey in enumerate(journeys_data):
        journey = _require_mapping(raw_journey, journeys_path / f"[{index}]")
        _reject_unknown(
            journey,
            {
                "identifier", "action", "business_object", "template", "priority",
                "required_entities", "optional_entities", "description", "examples",
            },
            journeys_path,
            "journey",
        )
        template_id = _require_string(
            journey.get("template"), journeys_path, f"[{index}].template"
        )
        steps = compile_template(template_id)
        referenced_templates.add(template_id)
        journey_id = _require_string(
            journey.get("identifier"), journeys_path, f"[{index}].identifier"
        )
        if journey_id.casefold() in journey_ids:
            raise PackCompileError(journeys_path, f"duplicate journey {journey_id!r}")
        journey_ids.add(journey_id.casefold())
        action = _require_string(
            journey.get("action"), journeys_path, f"[{index}].action"
        )
        business_object = _require_string(
            journey.get("business_object"), journeys_path, f"[{index}].business_object"
        )
        journey_priority = journey.get("priority", 0)
        if isinstance(journey_priority, bool) or not isinstance(journey_priority, int):
            raise PackCompileError(journeys_path, f"[{index}].priority must be an integer")
        signature_priority = (
            action.casefold(), business_object.casefold(), journey_priority
        )
        if signature_priority in signature_priorities:
            raise PackCompileError(
                journeys_path,
                f"ambiguous journey priority for {action}/{business_object}",
            )
        signature_priorities.add(signature_priority)
        journeys.append(
            JourneyDefinition(
                identifier=journey_id,
                action=action,
                business_object=business_object,
                steps=steps,
                required_entities=_string_list(
                    journey.get("required_entities", []),
                    journeys_path,
                    f"[{index}].required_entities",
                ),
                optional_entities=_string_list(
                    journey.get("optional_entities", []),
                    journeys_path,
                    f"[{index}].optional_entities",
                ),
                template_id=template_id,
                priority=journey_priority,
                description=str(journey.get("description", "")),
                examples=_string_list(
                    journey.get("examples", []), journeys_path, f"[{index}].examples"
                ),
            )
        )

    searchable_terms = {term.casefold() for term in vocabulary | phrases}
    for journey in journeys:
        if journey.business_object.casefold() not in searchable_terms:
            raise PackCompileError(
                journeys_path,
                f"unreachable journey {journey.identifier!r}: business object "
                f"{journey.business_object!r} is not searchable",
            )

    aliases_data = _require_mapping(
        manifest.get("action_aliases", {}), manifest_path
    )
    aliases: dict[str, tuple[str, float]] = {}
    normalized_aliases: set[str] = set()
    for phrase, raw_alias in aliases_data.items():
        if phrase.casefold() in normalized_aliases:
            raise PackCompileError(manifest_path, f"conflicting alias {phrase!r}")
        normalized_aliases.add(phrase.casefold())
        alias = _require_mapping(raw_alias, manifest_path)
        _reject_unknown(alias, {"action", "confidence"}, manifest_path, "alias")
        action = _require_string(
            alias.get("action"), manifest_path, f"action_aliases.{phrase}.action"
        )
        confidence = alias.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            raise PackCompileError(
                manifest_path,
                f"action_aliases.{phrase}.confidence must be numeric",
            )
        aliases[phrase] = (action, float(confidence))

    object_aliases_data = _require_mapping(
        manifest.get("object_aliases", {}), manifest_path
    )
    object_aliases: dict[str, tuple[str, float]] = {}
    normalized_object_aliases: set[str] = set()
    for phrase, raw_alias in object_aliases_data.items():
        if phrase.casefold() in normalized_object_aliases:
            raise PackCompileError(manifest_path, f"conflicting object alias {phrase!r}")
        normalized_object_aliases.add(phrase.casefold())
        alias = _require_mapping(raw_alias, manifest_path)
        _reject_unknown(
            alias, {"business_object", "confidence"}, manifest_path, "object alias"
        )
        business_object = _require_string(
            alias.get("business_object"),
            manifest_path,
            f"object_aliases.{phrase}.business_object",
        )
        confidence = alias.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            raise PackCompileError(
                manifest_path,
                f"object_aliases.{phrase}.confidence must be numeric",
            )
        object_aliases[phrase] = (business_object, float(confidence))

    fixtures: list[DomainFixture] = []
    for index, raw_fixture in enumerate(
        _require_list(fixtures_data, fixtures_path, "fixtures")
    ):
        fixture = _require_mapping(raw_fixture, fixtures_path / f"[{index}]")
        _reject_unknown(
            fixture,
            {"text", "expected_journey", "business_action", "business_object", "intent_mode"},
            fixtures_path,
            "fixture",
        )
        try:
            mode = IntentMode(fixture.get("intent_mode", IntentMode.HIGH_LEVEL_JOURNEY))
        except ValueError as error:
            raise PackCompileError(fixtures_path, f"[{index}].intent_mode is invalid") from error
        fixtures.append(
            DomainFixture(
                _require_string(fixture.get("text"), fixtures_path, f"[{index}].text"),
                _require_string(
                    fixture.get("expected_journey"), fixtures_path, f"[{index}].expected_journey"
                ),
                _require_string(
                    fixture.get("business_action"), fixtures_path, f"[{index}].business_action"
                ),
                _require_string(
                    fixture.get("business_object"), fixtures_path, f"[{index}].business_object"
                ),
                mode,
            )
        )

    source = {
        "manifest": manifest,
        "vocabulary": vocabulary_data,
        "journeys": journeys_data,
        "templates": templates_data,
        "phrases": phrases_data,
        "entities": entities_data,
        "fixtures": fixtures_data,
    }
    try:
        return DomainPack(
            identifier=identifier,
            version=version,
            vocabulary=vocabulary,
            journeys=tuple(journeys),
            action_aliases=aliases,
            content_digest=_digest(source),
            contract_version=contract_version,
            priority=priority,
            phrases=phrases,
            entity_definitions=entity_definitions,
            fixtures=tuple(fixtures),
            description=description,
            object_aliases=object_aliases,
        )
    except ValueError as error:
        raise PackCompileError(pack_directory, str(error)) from error


def load_policy_pack(path: str | Path) -> DecisionPolicy:
    policy_path = Path(path)
    data = _require_mapping(_load_json(policy_path), policy_path)
    allowed = {
        field.name
        for field in DecisionPolicy.__dataclass_fields__.values()
        if field.init and field.name != "content_digest"
    }
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise PackCompileError(
            policy_path, f"unknown policy fields: {', '.join(unknown)}"
        )
    try:
        return DecisionPolicy(**data, content_digest=_digest(data))
    except (TypeError, ValueError) as error:
        raise PackCompileError(policy_path, str(error)) from error


def load_framework_manifest(path: str | Path):
    from itirf.composition import ComponentReference, FrameworkManifest

    manifest_path = Path(path)
    data = _require_mapping(_load_json(manifest_path), manifest_path)
    _reject_unknown(
        data,
        {
            "identifier",
            "client_identifier",
            "version",
            "contract_version",
            "provider",
            "domain_packs",
            "policy",
        },
        manifest_path,
        "framework manifest",
    )
    identifier = _require_string(data.get("identifier"), manifest_path, "identifier")
    client_identifier = _require_string(
        data.get("client_identifier"), manifest_path, "client_identifier"
    )
    version = _require_string(data.get("version"), manifest_path, "version")
    if version not in SUPPORTED_FRAMEWORK_MANIFEST_VERSIONS:
        raise PackCompileError(
            manifest_path, f"unsupported framework manifest version {version!r}"
        )
    contract_version = _require_string(
        data.get("contract_version"), manifest_path, "contract_version"
    )
    if contract_version != "1.6.0":
        raise PackCompileError(
            manifest_path, f"unsupported framework contract version {contract_version!r}"
        )

    provider = _require_mapping(data.get("provider"), manifest_path)
    _reject_unknown(provider, {"name", "configuration"}, manifest_path, "provider")
    provider_name = _require_string(provider.get("name"), manifest_path, "provider.name")
    provider_configuration = _require_mapping(
        provider.get("configuration", {}), manifest_path
    )
    sensitive_fragments = ("secret", "password", "token", "api_key", "apikey")
    sensitive_keys = sorted(
        key
        for key in provider_configuration
        if any(fragment in key.casefold() for fragment in sensitive_fragments)
    )
    if sensitive_keys:
        raise PackCompileError(
            manifest_path,
            "provider credentials must be supplied at runtime, not in the manifest: "
            + ", ".join(sensitive_keys),
        )

    def component_reference(value: Any, field: str) -> ComponentReference:
        item = _require_mapping(value, manifest_path)
        _reject_unknown(item, {"identifier", "version"}, manifest_path, field)
        return ComponentReference(
            _require_string(item.get("identifier"), manifest_path, f"{field}.identifier"),
            _require_string(item.get("version"), manifest_path, f"{field}.version"),
        )

    domain_packs = tuple(
        component_reference(item, f"domain_packs[{index}]")
        for index, item in enumerate(
            _require_list(data.get("domain_packs"), manifest_path, "domain_packs")
        )
    )
    policy = component_reference(data.get("policy"), "policy")
    try:
        return FrameworkManifest(
            identifier=identifier,
            client_identifier=client_identifier,
            version=version,
            contract_version=contract_version,
            provider_name=provider_name,
            provider_configuration=provider_configuration,
            domain_packs=domain_packs,
            policy=policy,
            content_digest=_digest(data),
        )
    except ValueError as error:
        raise PackCompileError(manifest_path, str(error)) from error