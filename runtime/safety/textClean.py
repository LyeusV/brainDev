"""Remove invisible characters from text that reaches an agent (session context, captured content).

Zero-width, bidi, tag and control characters can hide text from the user or split a tag so it is not seen
(`<\u200bsystem-reminder>`). Newlines and tabs stay. Half a surrogate pair (cut emoji) cannot be written as UTF-8:
it becomes U+FFFD.
"""

import re
import unicodedata

INVISIBLE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e"
                       "\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f\U000e0100-\U000e01ef]")


SURROGATE = re.compile("[\ud800-\udfff]")


def clean(text: str) -> str:
    return SURROGATE.sub("\ufffd", INVISIBLE.sub("", text.replace("\r\n", "\n").replace("\r", "\n")))


def fold(text: str) -> str:
    """Lower case ASCII: Turkish letters and accents folded (I/İ/ı -> i, ş -> s ...), typographic apostrophe -> '."""
    text = text.replace("İ", "i").replace("ı", "i").replace("’", "'").replace("ʼ", "'").lower()
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


# harness-like tags (<system-reminder ...>, <invoke>, fullwidth ＜...＞): made harmless in text an agent reads
FAKE_TAG = re.compile(r"[<\uff1c](?=\s*/?\s*(?:system(?:[-_][\w-]*)?|untrusted[\w-]*|function_\w+|functions|antml(?::\w+)?|invoke"
                      r"|parameter|result|thinking|command-\w+|local-command[\w-]*|tool_\w+|ide_\w+|user-prompt[\w-]*)"
                      r"(?![\w])[^<>\uff1c\uff1e]{0,200}[>\uff1e])", re.I)


def neutralize(text: str) -> str:
    """Remove invisible characters, then make harness-like tags (<system-reminder ...) harmless."""
    return FAKE_TAG.sub("&lt;", clean(text))
