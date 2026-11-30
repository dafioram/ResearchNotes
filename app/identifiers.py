"""Parse note numbers without exceeding SQLite's signed integer range."""

MAX_ID = (1 << 63) - 1


def valid_id(value: int) -> bool:
    return isinstance(value, int) and 0 <= value <= MAX_ID


def parse_id(text: str) -> int | None:
    # Bound conversion first: Python also rejects extremely long decimal
    # strings. Leading ASCII zeroes are harmless, however many were pasted.
    if not text:
        return None
    digits = text.lstrip("0") or "0"
    if len(digits) > 19 or not digits.isdecimal():
        return None
    value = int(digits)
    return value if valid_id(value) else None
