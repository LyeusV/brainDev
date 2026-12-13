"""Remove invisible characters from text that reaches an agent (session context, captured content).

Zero-width, bidi and control characters can hide text from the user or split a tag so it is not seen
(`<\u200bsystem-reminder>`). Newlines and tabs stay.
"""

import re

INVISIBLE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e"
                       "\u2060-\u2064\u2066-\u2069\ufeff]")


def clean(text: str) -> str:
    return INVISIBLE.sub("", text.replace("\r\n", "\n"))
