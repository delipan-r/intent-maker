import unittest

from itirf.kernel.normalization import (
    DefaultSpellingNormalizer,
    DictionarySpellingNormalizer,
    OntologySpellingNormalizer,
)
from tests.support import TEST_INSURANCE_PACK


class OntologySpellingNormalizerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.normalizer = OntologySpellingNormalizer((TEST_INSURANCE_PACK,))

    def test_corrects_two_edit_typo_for_long_ontology_word(self) -> None:
        result = self.normalizer.normalize("Verify cleiam is created")

        self.assertEqual(result.corrected_text, "Verify claim is created")
        self.assertEqual(len(result.corrections), 1)
        self.assertEqual(result.corrections[0].original, "cleiam")
        self.assertEqual(result.corrections[0].corrected, "claim")
        self.assertEqual(result.corrections[0].edit_distance, 2)

    def test_preserves_identifiers_punctuation_and_exact_terms(self) -> None:
        text = "Verify claim CLM-100, policy POL-42 was created."

        result = self.normalizer.normalize(text)

        self.assertEqual(result.corrected_text, text)
        self.assertEqual(result.corrections, ())

    def test_dictionary_corrects_general_english_typo(self) -> None:
        normalizer = DictionarySpellingNormalizer()

        result = normalizer.normalize("Verify the claim was succesful")

        self.assertEqual(result.corrected_text, "Verify the claim was successful")
        self.assertEqual(result.corrections[0].source, "dictionary")

    def test_default_normalizer_composes_ontology_and_dictionary(self) -> None:
        normalizer = DefaultSpellingNormalizer((TEST_INSURANCE_PACK,))

        result = normalizer.normalize("Verify cleiam was succesful for CLM-100")

        self.assertEqual(
            result.corrected_text,
            "Verify claim was successful for CLM-100",
        )
        self.assertEqual(
            tuple(correction.source for correction in result.corrections),
            ("ontology", "dictionary"),
        )


if __name__ == "__main__":
    unittest.main()