from __future__ import annotations

from threading import Lock
from typing import Any, Callable

from itirf.contracts import RewriteCandidate


class LocalTransformersGrammarRewriter:
    def __init__(
        self,
        model_name: str,
        revision: str,
        generator: Callable[..., Any] | None = None,
        confidence: float = 0.9,
        maximum_tokens: int = 256,
    ) -> None:
        if not model_name.strip() or not revision.strip():
            raise ValueError("grammar model name and revision are required")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("grammar rewrite confidence must be between zero and one")
        if maximum_tokens < 1:
            raise ValueError("grammar rewrite token limit must be positive")
        self._model_name = model_name
        self._revision = revision
        self._generator = generator
        self._confidence = confidence
        self._maximum_tokens = maximum_tokens
        self._lock = Lock()

    def rewrite(self, value: str) -> RewriteCandidate | None:
        generator = self._generator_instance()
        prompt = (
            "Correct grammar and improve clarity without adding or removing test "
            "steps, conditions, facts, negation, modality, identifiers, or values: "
            f"{value}"
        )
        output = generator(
            prompt,
            do_sample=False,
            max_new_tokens=self._maximum_tokens,
            num_beams=1,
            truncation=True,
        )
        rewritten = self._output_text(output)
        if not rewritten or rewritten == value:
            return None
        return RewriteCandidate(rewritten, self._confidence, self.model_identifier)

    @property
    def model_identifier(self) -> str:
        return f"{self._model_name}@{self._revision}"

    def _generator_instance(self) -> Callable[..., Any]:
        generator = self._generator
        if generator is not None:
            return generator
        with self._lock:
            generator = self._generator
            if generator is None:
                from transformers import AutoModelForSeq2SeqLM, AutoTokenizer, pipeline

                tokenizer = AutoTokenizer.from_pretrained(
                    self._model_name,
                    revision=self._revision,
                    local_files_only=True,
                )
                model = AutoModelForSeq2SeqLM.from_pretrained(
                    self._model_name,
                    revision=self._revision,
                    local_files_only=True,
                )
                generator = pipeline(
                    "text2text-generation",
                    model=model,
                    tokenizer=tokenizer,
                    device=-1,
                )
                self._generator = generator
        return generator

    @staticmethod
    def _output_text(output: Any) -> str:
        if not isinstance(output, list) or not output or not isinstance(output[0], dict):
            raise ValueError("grammar model returned malformed output")
        text = output[0].get("generated_text")
        if not isinstance(text, str):
            raise ValueError("grammar model output is missing generated_text")
        return text.strip()