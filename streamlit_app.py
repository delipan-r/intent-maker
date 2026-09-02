from __future__ import annotations

import hmac
import json
import os

from dataclasses import asdict
from pathlib import Path

from itirf import (
    ArtifactExportService,
    ClientPrincipal,
    ClientStorageFactory,
    ConversionStatus,
    DeploymentBinding,
    OidcAuthenticator,
    OidcConfiguration,
    ReviewerCorrection,
    ReviewStatus,
    build_hybrid_runtime_bundle,
    check_runtime_readiness,
    ontology_provider_configuration,
    override_runtime_provider,
    serialize_structured_intent,
)
from itirf.adapters import create_default_provider_registry, ontology_proposals_from_mapping
from itirf.adapters import GLiNER2OntologyCandidateProvider, GLiNER2Provider
from itirf.cli import load_deployment_bundle
from itirf.evaluation import EvaluationReport
from itirf.ingestion import SourceIngestionService
from itirf.pack_builder import (
    OntologyReviewService,
    compare_proposals_to_definition,
    definition_from_domain_pack,
    pack_definition_from_mapping,
    pack_definition_to_mapping,
)
from itirf.pack_publisher import PrivatePackPublisher
from itirf.review import ReviewService


_CORRECTION_FIELDS = (
    "source_text",
    "domain",
    "journey",
    "business_action",
    "business_object",
    "expected_outcome",
)

_DEVELOPMENT_AUTHENTICATED = "_itirf_development_authenticated"
_ACTIVE_PROVIDER = "_itirf_active_provider"


def _build_corrections(result, values: dict[str, str]) -> tuple[ReviewerCorrection, ...]:
    originals = {
        "source_text": result.source_text,
        "domain": result.domain,
        "journey": result.journey,
        "business_action": None,
        "business_object": None,
        "expected_outcome": None,
    }
    corrections = []
    for field in _CORRECTION_FIELDS:
        corrected_value = values.get(field, "").strip()
        original_value = originals[field]
        if corrected_value and corrected_value != (original_value or ""):
            corrections.append(
                ReviewerCorrection(field, original_value, corrected_value)
            )
    return tuple(corrections)


def _oidc_configuration() -> OidcConfiguration:
    return OidcConfiguration(
        os.environ["ITIRF_OIDC_ISSUER"],
        os.environ["ITIRF_OIDC_AUDIENCE"],
        os.environ["ITIRF_OIDC_JWKS_URL"],
    )


def _authenticated_principal(
    st, bundle, configuration: OidcConfiguration | None = None
) -> ClientPrincipal:
    client_identifier = bundle.manifest.client_identifier
    authorization = st.context.headers.get("Authorization", "")
    if _development_mode():
        expected_token = os.environ.get("ITIRF_DEV_BEARER_TOKEN", "")
        subject = os.environ.get("ITIRF_DEV_SUBJECT", "")
        if len(expected_token) < 32 or not subject.strip():
            raise PermissionError("development authentication is not configured")
        if authorization:
            if not authorization.startswith("Bearer "):
                raise PermissionError("valid bearer authentication is required")
            token = authorization.removeprefix("Bearer ").strip()
            if not hmac.compare_digest(token, expected_token):
                raise PermissionError("development bearer authentication failed")
        elif not st.session_state.get(_DEVELOPMENT_AUTHENTICATED, False):
            with st.form("development_sign_in"):
                st.subheader("Development sign in")
                token = st.text_input("Development bearer token", type="password")
                st.caption(
                    "In AI semantic mapping mode, the first result may take about a "
                    "minute while GLiNER2 loads."
                )
                submitted = st.form_submit_button("Sign in", type="primary")
            if not submitted:
                st.stop()
            if not hmac.compare_digest(token.strip(), expected_token):
                st.error("Development bearer authentication failed")
                st.stop()
            st.session_state[_DEVELOPMENT_AUTHENTICATED] = True
        return ClientPrincipal(
            client_identifier,
            subject,
            (
                "reviewer",
                "resolver",
                "replayer",
                "exporter",
                "ontology-curator",
                "ontology-approver",
                "ontology-publisher",
            ),
            "development",
        )
    if not authorization.startswith("Bearer "):
        raise PermissionError("valid bearer authentication is required")
    token = authorization.removeprefix("Bearer ").strip()
    configuration = configuration or _oidc_configuration()
    binding = DeploymentBinding(
        client_identifier,
        client_identifier,
        bundle.manifest.content_digest,
    )
    return OidcAuthenticator(configuration, binding).authenticate(
        token
    )


def _development_mode() -> bool:
    mode = os.environ.get("ITIRF_AUTH_MODE", "oidc").casefold()
    environment = os.environ.get("ITIRF_ENVIRONMENT", "production").casefold()
    if mode == "development":
        if environment != "development":
            raise PermissionError("development authentication is forbidden outside development")
        return True
    if mode != "oidc":
        raise ValueError("ITIRF_AUTH_MODE must be oidc or development")
    return False


def _load_hybrid_bundle(deployment_root: str, model_name: str):
    baseline = load_deployment_bundle(deployment_root)
    ontology_configuration = ontology_provider_configuration(baseline.domain_packs)
    challenger = override_runtime_provider(
        baseline,
        create_default_provider_registry(),
        "gliner2",
        model_name=model_name,
        **ontology_configuration,
    )
    return build_hybrid_runtime_bundle(challenger, baseline)


def _record_active_provider(st, provider_name: str) -> None:
    previous = st.session_state.get(_ACTIVE_PROVIDER)
    if previous is not None and previous != provider_name:
        st.session_state.pop("result", None)
        st.session_state.pop("case", None)
    st.session_state[_ACTIVE_PROVIDER] = provider_name


def _spelling_corrections(result) -> tuple[str, ...]:
    record = next(
        (item for item in result.trace if item.stage == "spelling_normalization"),
        None,
    )
    if record is None or record.outcome != "CORRECTED":
        return ()
    return tuple(item.split(":distance=", 1)[0] for item in record.evidence)


def _provider_failure_message(result) -> str | None:
    if result.provider_failure is None:
        return None
    retryable = "Retryable" if result.provider_failure.retryable else "Not retryable"
    return (
        f"{result.provider_failure.code}: {result.provider_failure.message} "
        f"({retryable})"
    )


def _render_pack_builder(
    st,
    bundle,
    principal: ClientPrincipal,
    storage: ClientStorageFactory,
    deployment_root: str,
) -> None:
    st.header("Private Pack Builder")
    st.caption(
        f"Client: {bundle.manifest.client_identifier} | "
        "AI proposals remain drafts until two-person approval, validation and publication."
    )
    repository = storage.pack_draft_repository()
    service = OntologyReviewService(
        repository,
        bundle.manifest.client_identifier,
        principal,
        audit_sink=storage.audit_store(),
    )

    with st.expander("Create draft", expanded=not repository.list()):
        draft_identifier = st.text_input("Draft identifier", key="pack_draft_identifier")
        pack_identifier = st.text_input("Pack identifier", key="pack_identifier")
        uploads = st.file_uploader(
            "Client materials",
            type=("txt", "md", "csv", "json", "yaml", "yml", "docx", "xlsx"),
            accept_multiple_files=True,
        )
        if st.button(
            "Create draft",
            type="primary",
            disabled=not draft_identifier.strip() or not pack_identifier.strip() or not uploads,
        ):
            ingestion = SourceIngestionService(bundle.manifest.client_identifier, principal)
            sources = tuple(
                ingestion.ingest(upload.name, upload.getvalue()) for upload in uploads
            )
            service.create(draft_identifier.strip(), pack_identifier.strip(), sources)
            st.rerun()

    drafts = repository.list()
    if not drafts:
        st.info("Create a draft from existing test cases, requirements, glossaries or API specifications.")
        return
    selected_identifier = st.selectbox(
        "Draft",
        tuple(item.draft.identifier for item in drafts),
    )
    aggregate = repository.get(selected_identifier)
    st.markdown(
        f"**{aggregate.draft.pack_identifier}** | Revision {aggregate.draft.revision} | "
        f"Status: **{aggregate.draft.status.value}**"
    )
    st.caption(
        f"Sources: {len(aggregate.sources)} | Sections: {len(aggregate.sections)} | "
        f"Candidates: {len(aggregate.proposals.candidates) if aggregate.proposals else 0}"
    )

    for source in aggregate.sources:
        with st.expander(source.filename):
            for section in aggregate.sections:
                if section.source_identifier == source.identifier:
                    st.markdown(f"**{section.locator}**")
                    st.caption(f"Evidence section ID: {section.identifier}")
                    st.text(section.text)

    active_pack = next(
        (pack for pack in bundle.domain_packs if pack.identifier == aggregate.draft.pack_identifier),
        None,
    )
    if aggregate.draft.status.value == "INGESTED":
        proposal_upload = st.file_uploader(
            "AI proposal JSON", type=("json",), key="pack_proposals"
        )
        if st.button("Validate and apply AI proposals", disabled=proposal_upload is None):
            value = json.loads(proposal_upload.getvalue())
            if not isinstance(value, dict):
                raise ValueError("ontology proposals must be a JSON object")
            service.record_proposals(
                selected_identifier,
                ontology_proposals_from_mapping(value, aggregate.sections),
            )
            st.rerun()
        if active_pack is not None and st.button("Extract constrained GLiNER2 candidates"):
            model_name = os.environ.get("ITIRF_GLINER2_MODEL", "fastino/gliner2-base-v1")
            provider = GLiNER2Provider(
                model_name=model_name,
                **ontology_provider_configuration((active_pack,)),
            )
            proposals = GLiNER2OntologyCandidateProvider(provider).propose(aggregate.sections)
            service.record_proposals(selected_identifier, proposals)
            st.rerun()

    if aggregate.proposals is not None:
        st.subheader("Evidence-linked AI proposals")
        for candidate in aggregate.proposals.candidates:
            with st.expander(f"{candidate.kind.value}: {candidate.canonical_value}"):
                st.caption(f"Grounding: {candidate.grounding.value}")
                for evidence in candidate.evidence:
                    st.text(evidence.quote)

    if aggregate.draft.status.value in {"IN_REVIEW", "CHANGES_REQUIRED"}:
        reviewed_upload = st.file_uploader(
            "Reviewed definition JSON", type=("json",), key="reviewed_pack_definition"
        )
        if st.button(
            "Apply reviewed definition",
            disabled=reviewed_upload is None,
        ):
            value = json.loads(reviewed_upload.getvalue())
            if not isinstance(value, dict):
                raise ValueError("reviewed pack definition must be a JSON object")
            service.set_definition(
                selected_identifier, pack_definition_from_mapping(value)
            )
            st.rerun()
        if active_pack is not None:
            proposed_version = st.text_input("Proposed pack version", value=active_pack.version)
            active_definition = definition_from_domain_pack(
                active_pack, proposed_version.strip()
            )
            st.download_button(
                "Download active definition JSON",
                json.dumps(
                    pack_definition_to_mapping(active_definition),
                    sort_keys=True,
                    indent=2,
                ),
                file_name=f"{active_pack.identifier}-reviewed-definition.json",
                mime="application/json",
            )
            if st.button("Use active pack as reviewed definition"):
                service.set_definition(selected_identifier, active_definition)
                st.rerun()

    if aggregate.definition is not None:
        st.subheader("Reviewed definition")
        st.json(
            {
                "identifier": aggregate.definition.identifier,
                "version": aggregate.definition.version,
                "journeys": [journey.identifier for journey in aggregate.definition.journeys],
                "templates": {
                    journey.template_id: [step.intent for step in journey.steps]
                    for journey in aggregate.definition.journeys
                },
            }
        )
        if aggregate.proposals is not None:
            st.subheader("AI proposal disposition")
            st.json(
                compare_proposals_to_definition(
                    aggregate.proposals, aggregate.definition
                )
            )

    if aggregate.draft.status.value in {"IN_REVIEW", "FIRST_APPROVED"}:
        if st.button("Approve complete revision"):
            try:
                service.approve(selected_identifier)
                st.rerun()
            except PermissionError as error:
                st.error(str(error))
    if aggregate.approvals:
        st.caption("Approvers: " + ", ".join(item.approver_subject for item in aggregate.approvals))

    compiled_root = storage.client_root / "compiled-packs" / selected_identifier
    if aggregate.draft.status.value == "SECOND_APPROVED":
        if st.button("Validate deterministic pack"):
            service.validate(selected_identifier, compiled_root)
            st.rerun()

    if aggregate.draft.status.value == "VALIDATED":
        evaluation_upload = st.file_uploader(
            "Evaluation report JSON", type=("json",), key="pack_evaluation"
        )
        checkpoint_digest = st.text_input("Checkpoint digest")
        if st.button(
            "Publish exact version",
            type="primary",
            disabled=evaluation_upload is None or len(checkpoint_digest.strip()) != 64,
        ):
            evaluation = EvaluationReport(**json.loads(evaluation_upload.getvalue()))
            PrivatePackPublisher(
                deployment_root,
                repository,
                bundle.manifest.client_identifier,
                principal,
                audit_sink=storage.audit_store(),
            ).publish(
                selected_identifier,
                evaluation,
                checkpoint_digest=checkpoint_digest.strip(),
            )
            st.success("Pack published. Reload the application to use the new exact version.")

    with st.expander("Rollback published pack"):
        rollback_version = st.text_input("Published version", key="rollback_pack_version")
        if st.button("Rollback", disabled=not rollback_version.strip()):
            PrivatePackPublisher(
                deployment_root,
                repository,
                bundle.manifest.client_identifier,
                principal,
                audit_sink=storage.audit_store(),
            ).rollback(aggregate.draft.pack_identifier, rollback_version.strip())
            st.success(f"Activated {aggregate.draft.pack_identifier}@{rollback_version.strip()}")


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="ITIRF Review", layout="wide")
    st.title("ITIRF Review")
    deployment_root = os.environ.get("ITIRF_DEPLOYMENT_ROOT")
    if not deployment_root:
        st.error("ITIRF_DEPLOYMENT_ROOT is required")
        st.stop()
    manifest_bundle = load_deployment_bundle(deployment_root)
    client_identifier = manifest_bundle.manifest.client_identifier
    data_root = os.environ.get("ITIRF_DATA_ROOT")
    if not data_root:
        st.error("ITIRF_DATA_ROOT is required")
        st.stop()
    try:
        development = _development_mode()
        oidc_configuration = None if development else _oidc_configuration()
        principal = _authenticated_principal(
            st, manifest_bundle, oidc_configuration
        )
    except (KeyError, OSError, PermissionError, ValueError) as error:
        st.error(str(error))
        st.stop()
    workspace = st.sidebar.radio(
        "Workspace", ("Intent review", "Private Pack Builder")
    )
    if workspace == "Private Pack Builder":
        binding = DeploymentBinding(
            client_identifier,
            client_identifier,
            manifest_bundle.manifest.content_digest,
        )
        storage = ClientStorageFactory(data_root, binding)
        try:
            _render_pack_builder(
                st, manifest_bundle, principal, storage, deployment_root
            )
        except (KeyError, OSError, PermissionError, RuntimeError, ValueError) as error:
            st.error(str(error))
        return
    bundle = manifest_bundle
    if development:
        resolution_mode = st.segmented_control(
            "Resolution mode",
            ("AI semantic mapping", "Deterministic only"),
            default="AI semantic mapping",
            help=(
                "AI maps natural language to the private ontology first. Deterministic "
                "logic validates the result and falls back when AI is uncertain."
            ),
        )
        _record_active_provider(st, resolution_mode)
        if resolution_mode == "AI semantic mapping":
            model_name = os.environ.get(
                "ITIRF_GLINER2_MODEL", "fastino/gliner2-base-v1"
            )
            try:
                load_hybrid_bundle = st.cache_resource(show_spinner=False)(
                    _load_hybrid_bundle
                )
                bundle = load_hybrid_bundle(deployment_root, model_name)
            except (OSError, RuntimeError, ValueError) as error:
                st.error(f"AI semantic mapping is unavailable: {error}")
                st.info("Select Deterministic only to continue without GLiNER2.")
                st.stop()
    else:
        _record_active_provider(st, bundle.manifest.provider_name)
    try:
        check_runtime_readiness(
            bundle,
            data_root,
            development=development,
            oidc_configuration=oidc_configuration,
        )
    except (KeyError, OSError, PermissionError, ValueError) as error:
        st.error(str(error))
        st.stop()
    binding = DeploymentBinding(
        client_identifier,
        client_identifier,
        bundle.manifest.content_digest,
    )
    storage = ClientStorageFactory(data_root, binding)
    bundle = bundle.with_feedback_source(storage.feedback_store())
    repository = storage.sqlite_store(bundle.manifest.contract_version)
    audit_store = repository
    service = ReviewService(
        repository,
        client_identifier,
        principal,
        audit_sink=audit_store,
    )
    framework = bundle.build_framework()

    source = st.text_area("Test intent", height=120)
    if st.button("Resolve", type="primary", disabled=not source.strip()):
        with st.spinner("Resolving intent..."):
            result = framework.resolve(source, principal=principal)
        st.session_state["result"] = result
        if result.conversion_status == ConversionStatus.NEEDS_HUMAN_REVIEW:
            st.session_state["case"] = service.create(result)

    result = st.session_state.get("result")
    if result is not None:
        st.subheader(result.conversion_status.value)
        failure_message = _provider_failure_message(result)
        if failure_message is not None:
            st.error(failure_message)
        corrections = _spelling_corrections(result)
        if corrections:
            st.info(
                "Spelling corrected for semantic mapping: "
                + ", ".join(corrections)
            )
        hybrid_trace = next(
            (item for item in reversed(result.trace) if item.stage == "hybrid_selection"),
            None,
        )
        if hybrid_trace is not None:
            st.caption(
                f"Hybrid decision: {hybrid_trace.outcome.replace('_', ' ').title()} — "
                f"{hybrid_trace.evidence[0]}"
            )
        st.json({
            "domain": result.domain,
            "journey": result.journey,
            "confidence": result.confidence.overall if result.confidence else None,
            "ambiguities": result.ambiguities,
            "suggestions": [suggestion.value for suggestion in result.suggestions],
            "steps": [step.intent for step in result.steps],
            "provider_failure": (
                asdict(result.provider_failure)
                if result.provider_failure is not None
                else None
            ),
        })

    case = st.session_state.get("case")
    if case is not None:
        st.subheader(f"Review {case.identifier}")
        pending = case.status == ReviewStatus.PENDING
        reason = st.text_input(
            "Decision reason", key=f"review_reason_{case.identifier}"
        )
        corrected_source = st.text_area(
            "Corrected source text",
            value=case.result.source_text,
            disabled=not pending,
            key=f"review_source_{case.identifier}",
            help="Refer to the client-approved requirement, user story, or test case.",
        )
        domain_options = ("",) + tuple(
            pack.identifier for pack in bundle.domain_packs
        )
        selected_domain = st.selectbox(
            "Corrected domain",
            domain_options,
            index=(
                domain_options.index(case.result.domain)
                if case.result.domain in domain_options
                else 0
            ),
            disabled=not pending,
            key=f"review_domain_{case.identifier}",
            help="Refer to the approved business process and private domain manifest.",
        )
        selected_pack = next(
            (pack for pack in bundle.domain_packs if pack.identifier == selected_domain),
            None,
        )
        journey_options = ("",) + tuple(
            journey.identifier for journey in selected_pack.journeys
        ) if selected_pack is not None else ("",)
        selected_journey = st.selectbox(
            "Corrected journey",
            journey_options,
            index=(
                journey_options.index(case.result.journey)
                if case.result.journey in journey_options
                else 0
            ),
            disabled=not pending,
            key=f"review_journey_{case.identifier}",
            help="Refer to the selected domain's approved business_journeys.json.",
        )
        corrected_action = st.text_input(
            "Corrected business action",
            disabled=not pending,
            key=f"review_action_{case.identifier}",
            help="Refer to the journey definition and approved action aliases.",
        )
        corrected_object = st.text_input(
            "Corrected business object",
            disabled=not pending,
            key=f"review_object_{case.identifier}",
            help="Refer to the journey definition, vocabulary, and phrases.",
        )
        corrected_outcome = st.text_area(
            "Corrected expected outcome",
            disabled=not pending,
            key=f"review_outcome_{case.identifier}",
            help="Refer to approved acceptance criteria or the test-management record.",
        )
        corrections = _build_corrections(
            case.result,
            {
                "source_text": corrected_source,
                "domain": selected_domain,
                "journey": selected_journey,
                "business_action": corrected_action,
                "business_object": corrected_object,
                "expected_outcome": corrected_outcome,
            },
        )
        approve, reject = st.columns(2)
        if approve.button("Approve", disabled=not pending):
            st.session_state["case"] = service.approve(
                case.identifier, corrections, reason
            )
            st.rerun()
        if reject.button("Reject", disabled=not reason.strip() or case.status != ReviewStatus.PENDING):
            st.session_state["case"] = service.reject(case.identifier, reason)
            st.rerun()
        if case.status == ReviewStatus.APPROVED:
            if st.button("Apply corrections and re-resolve", type="primary"):
                try:
                    st.session_state["case"] = service.resolve_approved(
                        case.identifier, bundle
                    )
                    st.session_state["result"] = st.session_state["case"].final_result
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))

        final_result = case.final_result
        if final_result is not None:
            principal.require_role("exporter")
            export_service = ArtifactExportService(
                client_identifier,
                final_result.metadata.configuration_digest,
                principal,
                storage.artifact_store(
                    final_result.metadata.configuration_digest,
                    final_result.metadata.contract_version,
                ),
                audit_store,
            )
            st.subheader("Final resolved intent")
            st.success(
                f"{final_result.conversion_status.value}: "
                f"{final_result.domain} / {final_result.journey}"
            )
            st.markdown("**Final steps**")
            for index, step in enumerate(final_result.steps, start=1):
                target = f" — {step.target}" if step.target else ""
                st.write(f"{index}. {step.intent}{target}")
            complete_json = serialize_structured_intent(final_result)
            if st.download_button(
                "Export structured-intent JSON",
                complete_json,
                file_name=f"{case.identifier}-structured-intent.json",
                mime="application/json",
            ):
                export_service.export_structured_intent(
                    f"{case.identifier}-structured-intent",
                    final_result,
                )

        if case.status in (
            ReviewStatus.APPROVED,
            ReviewStatus.RESOLVED,
            ReviewStatus.REJECTED,
        ):
            if st.button("Archive"):
                st.session_state["case"] = service.archive(case.identifier)
                st.rerun()
        st.json([asdict(entry) for entry in case.history])


if __name__ == "__main__":
    main()