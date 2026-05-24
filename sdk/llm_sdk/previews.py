_MAX = 500


def truncate(text: str, max_chars: int = _MAX) -> str:
    return text[:max_chars]
