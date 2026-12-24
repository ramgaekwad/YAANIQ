"""Screen obvious location and contact details in public demo listing names."""

import re
import unicodedata

# This is a guard against accidental disclosure, not address verification.
_PRIVATE = re.compile(
    r"\b(?:flat|apt|plot|bungalow|floor|wing|gate|entrance|door|lane|road|rd|street|"
    r"galli|गल्ली|रोड|गेट|फ्लॅट|मंजिल|पत्ता|address|latitude|longitude|lat|lon|lng)\b"
    r"|(?:house|building|block|unit|tower|apartment|room|shop|sector|survey)\s*(?:no\.?\s*)?\d"
    r"|\b[a-z]-\d{2,}\b|\d{5,}|\d+\.\d{3,}|\d+\.\d+\s*,\s*[+-]?\d+\.\d+"
    r"|(?:\d[\s()+.-]*){9}|[@#:/]|www\.|maps\.",
    re.IGNORECASE,
)


def private_title(title: str) -> bool:
    text = unicodedata.normalize("NFKC", title)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return bool(_PRIVATE.search(text))


def public_title(title: str | None) -> str:
    return "Demo charger" if not title or private_title(title) else title
