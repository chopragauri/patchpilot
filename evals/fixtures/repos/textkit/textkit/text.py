import re
import string


def slugify(text: str) -> str:
    lowered = text.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    return lowered.strip("-")


def truncate(text: str, limit: int) -> str:
    if limit < 0:
        raise ValueError("limit")
    if len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3] + "..."


def word_count(text: str) -> int:
    return len(text.split())


def is_palindrome(text: str) -> bool:
    cleaned = "".join(character.lower() for character in text if character.isalnum())
    return cleaned == cleaned[::-1]


def normalize_ws(text: str) -> str:
    return " ".join(text.split())


def title_case(text: str) -> str:
    return " ".join(word[:1].upper() + word[1:].lower() if word else "" for word in text.split(" "))


def strip_punct(text: str) -> str:
    return text.translate(str.maketrans("", "", string.punctuation))


def wrap(text: str, width: int) -> str:
    if width <= 0:
        raise ValueError("width")
    words = text.split()
    if not words:
        return ""
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= width:
            current = f"{current} {word}"
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return "\n".join(lines)


def pluralize(count: int, singular: str, plural: str | None = None) -> str:
    form = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {form}"


def mask_email(email: str) -> str:
    if "@" not in email:
        raise ValueError("email")
    local, domain = email.split("@", 1)
    if not local:
        raise ValueError("email")
    return f"{local[0]}***@{domain}"
