import re
from typing import Any

from itirf.contracts import TextCorrection, TextNormalizationResult
from itirf.domain import DomainPack


_WORD_PATTERN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
_PROTECTED_LITERAL_PATTERN = re.compile(
    r"(?:\b[A-Z]{2,}[A-Z0-9]*[-_][A-Z0-9_-]+\b|"
    r"\b\d+(?:[./:-]\d+)+\b|\b\d+(?:\.\d+)?\b|"
    r"https?://\S+|\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|"
    r"['\"][^'\"]+['\"])",
    re.IGNORECASE,
)
_NEGATIONS = frozenset({"no", "not", "never", "without", "cannot", "can't", "don't"})
_MODALITIES = frozenset({"must", "should", "may", "might", "can", "could", "will", "would"})


def normalize_phrase(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def normalize_step(value: str) -> str:
    ignored = {"a", "an", "the", "to"}
    return " ".join(
        token for token in re.findall(r"[a-z0-9]+", value.casefold())
        if token not in ignored
    )


class OntologySpellingNormalizer:
    def __init__(
        self,
        domain_packs: tuple[DomainPack, ...],
        known_word=None,
    ) -> None:
        terms: set[str] = set()
        for pack in domain_packs:
            configured = (
                tuple(pack.vocabulary)
                + tuple(pack.phrases)
                + tuple(pack.action_aliases)
                + tuple(pack.object_aliases)
            )
            for value in configured:
                terms.update(normalize_phrase(value).split())
            for journey in pack.journeys:
                terms.update(normalize_phrase(journey.action).split())
                terms.update(normalize_phrase(journey.business_object).split())
        self._terms = tuple(sorted(term for term in terms if len(term) >= 4))
        self._known_word = known_word

    @property
    def terms(self) -> tuple[str, ...]:
        return self._terms

    def normalize(self, value: str) -> TextNormalizationResult:
        corrections: list[TextCorrection] = []
        parts: list[str] = []
        cursor = 0
        for match in _WORD_PATTERN.finditer(value):
            parts.append(value[cursor:match.start()])
            token = match.group()
            corrected, distance = self._correct_token(token)
            parts.append(corrected)
            if corrected != token:
                corrections.append(
                    TextCorrection(
                        token,
                        corrected,
                        match.start(),
                        match.end(),
                        distance,
                        "ontology",
                    )
                )
            cursor = match.end()
        parts.append(value[cursor:])
        return TextNormalizationResult(value, "".join(parts), tuple(corrections))

    def _correct_token(self, token: str) -> tuple[str, int]:
        folded = token.casefold()
        if (
            len(folded) < 4
            or folded in self._terms
            or token.isupper()
            or (self._known_word is not None and self._known_word(folded))
        ):
            return token, 0
        maximum_distance = 2 if len(folded) >= 5 else 1
        candidates: list[tuple[int, str]] = []
        for term in self._terms:
            if abs(len(term) - len(folded)) > maximum_distance:
                continue
            if self._is_inflection(folded, term):
                continue
            distance = _damerau_levenshtein(folded, term, maximum_distance)
            if distance <= maximum_distance:
                candidates.append((distance, term))
        if not candidates:
            return token, 0
        best_distance = min(distance for distance, _ in candidates)
        matches = [term for distance, term in candidates if distance == best_distance]
        if len(matches) != 1:
            return token, 0
        correction = matches[0]
        if token[0].isupper():
            correction = correction.capitalize()
        return correction, best_distance

    @staticmethod
    def _is_inflection(token: str, term: str) -> bool:
        return token in {
            f"{term}s",
            f"{term}es",
            f"{term}ed",
            f"{term}d",
            f"{term}ing",
        }


class DictionarySpellingNormalizer:
    def __init__(self, protected_terms: tuple[str, ...] = ()) -> None:
        self._protected_terms = frozenset(term.casefold() for term in protected_terms)
        try:
            from spellchecker import SpellChecker

            self._spellchecker: Any | None = SpellChecker(distance=2)
        except ImportError:
            self._spellchecker = None

    def normalize(self, value: str) -> TextNormalizationResult:
        if self._spellchecker is None:
            return TextNormalizationResult(value, value)
        corrections: list[TextCorrection] = []
        parts: list[str] = []
        cursor = 0
        for match in _WORD_PATTERN.finditer(value):
            parts.append(value[cursor:match.start()])
            token = match.group()
            corrected, distance = self._correct_token(token)
            parts.append(corrected)
            if corrected != token:
                corrections.append(
                    TextCorrection(
                        token,
                        corrected,
                        match.start(),
                        match.end(),
                        distance,
                        "dictionary",
                    )
                )
            cursor = match.end()
        parts.append(value[cursor:])
        return TextNormalizationResult(value, "".join(parts), tuple(corrections))

    def is_known(self, value: str) -> bool:
        return self._spellchecker is not None and bool(
            self._spellchecker.known((value.casefold(),))
        )

    def _correct_token(self, token: str) -> tuple[str, int]:
        folded = token.casefold()
        if (
            len(folded) < 4
            or folded in self._protected_terms
            or token.isupper()
            or self._spellchecker.known((folded,))
        ):
            return token, 0
        maximum_distance = 2 if len(folded) >= 5 else 1
        candidates = self._spellchecker.candidates(folded) or set()
        ranked = [
            (distance, candidate)
            for candidate in candidates
            if abs(len(candidate) - len(folded)) <= maximum_distance
            if (distance := _damerau_levenshtein(
                folded, candidate, maximum_distance
            )) <= maximum_distance
        ]
        if not ranked:
            return token, 0
        best_distance = min(distance for distance, _ in ranked)
        matches = sorted(
            candidate for distance, candidate in ranked if distance == best_distance
        )
        if len(matches) != 1:
            return token, 0
        correction = matches[0]
        if token[0].isupper():
            correction = correction.capitalize()
        return correction, best_distance


class DefaultSpellingNormalizer:
    def __init__(self, domain_packs: tuple[DomainPack, ...]) -> None:
        dictionary = DictionarySpellingNormalizer()
        self._ontology = OntologySpellingNormalizer(domain_packs, dictionary.is_known)
        self._dictionary = DictionarySpellingNormalizer(self._ontology.terms)

    def normalize(self, value: str) -> TextNormalizationResult:
        ontology = self._ontology.normalize(value)
        dictionary = self._dictionary.normalize(ontology.corrected_text)
        return TextNormalizationResult(
            value,
            dictionary.corrected_text,
            ontology.corrections + dictionary.corrections,
        )


class SemanticEquivalenceGate:
    def violations(self, original: str, proposed: str) -> tuple[str, ...]:
        violations: list[str] = []
        if self._protected_literals(original) != self._protected_literals(proposed):
            violations.append("protected_literals_changed")
        if self._keywords(original, _NEGATIONS) != self._keywords(proposed, _NEGATIONS):
            violations.append("negation_changed")
        if self._keywords(original, _MODALITIES) != self._keywords(proposed, _MODALITIES):
            violations.append("modality_changed")
        if len(proposed) > max(len(original) + 40, int(len(original) * 1.5)):
            violations.append("rewrite_too_long")
        return tuple(violations)

    @staticmethod
    def _protected_literals(value: str) -> tuple[str, ...]:
        return tuple(
            match.group().casefold()
            for match in _PROTECTED_LITERAL_PATTERN.finditer(value)
        )

    @staticmethod
    def _keywords(value: str, keywords: frozenset[str]) -> tuple[str, ...]:
        tokens = normalize_phrase(value).split()
        return tuple(sorted(token for token in tokens if token in keywords))


def _damerau_levenshtein(left: str, right: str, limit: int) -> int:
    if abs(len(left) - len(right)) > limit:
        return limit + 1
    rows = [list(range(len(right) + 1))]
    for left_index, left_character in enumerate(left, start=1):
        row = [left_index]
        for right_index, right_character in enumerate(right, start=1):
            cost = 0 if left_character == right_character else 1
            distance = min(
                rows[left_index - 1][right_index] + 1,
                row[right_index - 1] + 1,
                rows[left_index - 1][right_index - 1] + cost,
            )
            if (
                left_index > 1
                and right_index > 1
                and left_character == right[right_index - 2]
                and left[left_index - 2] == right_character
            ):
                distance = min(distance, rows[left_index - 2][right_index - 2] + 1)
            row.append(distance)
        rows.append(row)
    return rows[-1][-1]