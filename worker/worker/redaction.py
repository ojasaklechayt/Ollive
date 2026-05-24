import re

_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "email",
        re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b"),
        "[EMAIL]",
    ),
    (
        "phone",
        re.compile(r"\b(\+\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
        "[PHONE]",
    ),
    (
        "credit_card",
        re.compile(r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b"),
        "[CREDIT_CARD]",
    ),
    (
        "ssn",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        "[SSN]",
    ),
    (
        "api_key",
        re.compile(
            r"\b(?:sk|api_key|api-key|bearer|token|secret)[-_]?[A-Za-z0-9\-_\.]{16,}\b",
            re.IGNORECASE,
        ),
        "[API_KEY]",
    ),
]


def redact(text: str) -> tuple[str, list[str]]:
    """Return (redacted_text, list_of_pii_types_found)."""
    types_found: list[str] = []
    for name, pattern, placeholder in _PATTERNS:
        new_text, count = pattern.subn(placeholder, text)
        if count:
            text = new_text
            types_found.append(name)
    return text, types_found
