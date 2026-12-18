import re

STRIP_SEPARATORS_RE = re.compile(r"[\s\-\(\)\.]+")
ALLOWED_PHONE_CHARS_RE = re.compile(r"^\+?\d+$")
E164_PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")
COUNTRY_CODE_RE = re.compile(r"^\+[1-9]\d{0,3}$")


def normalize_phone_number(
    raw_phone: str, default_country_code: str = "+91"
) -> str:
    """Normalize a raw phone string into strict E.164 format (+[country][number])."""
    if not isinstance(raw_phone, str):
        raise ValueError("Phone number must be a string")

    cleaned = STRIP_SEPARATORS_RE.sub("", raw_phone.strip())
    if not cleaned:
        raise ValueError("Phone number is required")

    if not ALLOWED_PHONE_CHARS_RE.fullmatch(cleaned):
        raise ValueError(
            "Phone number must contain only digits, spaces, hyphens, "
            "parentheses, or a leading '+'"
        )

    if cleaned.startswith("00"):
        cleaned = f"+{cleaned[2:]}"

    if cleaned.startswith("+"):
        normalized = cleaned
    else:
        digits = cleaned.lstrip("0")
        if len(digits) < 7:
            raise ValueError("Phone number is too short")

        cc = default_country_code.strip()
        if not COUNTRY_CODE_RE.fullmatch(cc):
            cc = "+91"
        cc_digits = cc[1:]

        if len(digits) == len(cc_digits) + 10 and digits.startswith(cc_digits):
            normalized = f"+{digits}"
        else:
            normalized = f"+{cc_digits}{digits}"

    if not E164_PHONE_RE.fullmatch(normalized):
        raise ValueError(
            "Phone number must be a valid E.164 number with 8 to 15 digits"
        )

    return normalized
