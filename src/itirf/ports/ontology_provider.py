from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from itirf.contracts import OntologyCandidate, SourceSection, TemplateProposal


@dataclass(frozen=True)
class OntologyProposalBatch:
    candidates: tuple[OntologyCandidate, ...]
    templates: tuple[TemplateProposal, ...] = ()
    provider_name: str = ""
    provider_version: str = ""

    def __post_init__(self) -> None:
        if not self.provider_name.strip() or not self.provider_version.strip():
            raise ValueError("ontology proposal provider identity is required")
        identifiers = tuple(item.identifier for item in self.candidates)
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("ontology candidate identifiers must be unique")
        template_ids = tuple(item.identifier for item in self.templates)
        if len(set(template_ids)) != len(template_ids):
            raise ValueError("template proposal identifiers must be unique")


class OntologyCandidateProvider(Protocol):
    name: str
    version: str

    def propose(self, sections: tuple[SourceSection, ...]) -> OntologyProposalBatch: ...