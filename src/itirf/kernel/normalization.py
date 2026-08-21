import re


def normalize_phrase(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def normalize_step(value: str) -> str:
    ignored = {"a", "an", "the", "to"}
    return " ".join(
        token for token in re.findall(r"[a-z0-9]+", value.casefold())
        if token not in ignored
    )