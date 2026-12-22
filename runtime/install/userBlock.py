"""The user block of the brain's AGENTS.md: the user's own rules between START and END.

Deploy rewrites the rest of AGENTS.md from template/ but keeps the text between the markers byte for byte
(line endings included). A brain without the markers gets an empty block. Broken markers (one missing,
doubled, or in the wrong order) are never guessed at: deploy copies the file to trash/, warns and writes
an empty block. The manifest hashes only the managed part (managed()), so editing the block is not a
"changed managed file".
"""

FILE = "AGENTS.md"
START = "<!-- user rules start -->"
END = "<!-- user rules end -->"


def find(text: str) -> tuple[int, int] | None | bool:
    """(start, end) of the user content, None if there are no markers, False if the markers are broken."""
    starts, ends = text.count(START), text.count(END)
    if starts == ends == 0:
        return None
    if starts != 1 or ends != 1:
        return False
    a, b = text.index(START) + len(START), text.index(END)
    return (a, b) if a <= b else False


def decode(data: bytes) -> str:
    return data.decode("utf-8-sig", errors="surrogateescape")


def broken(data: bytes) -> bool:
    return find(decode(data)) is False


def managed(data: bytes) -> bytes:
    """The part deploy owns: the file without the user content, line endings as LF (hashed in the manifest)."""
    text = decode(data)
    span = find(text)
    if span:
        text = text[:span[0]] + "\n" + text[span[1]:]
    return text.replace("\r\n", "\n").encode("utf-8", errors="surrogateescape")


def user(data: bytes) -> str:
    """The user's own rules, "" without any."""
    text = decode(data)
    span = find(text)
    return text[span[0]:span[1]].strip() if span else ""


def merge(template: bytes, have: bytes | None) -> bytes:
    """The template with the user content of `have` (empty if missing or broken) between its markers."""
    new = decode(template)
    span = find(new)
    if not span:  # template without a block: nothing to keep
        return template
    old = decode(have) if have is not None else ""
    keep = find(old)
    user = old[keep[0]:keep[1]] if keep else new[span[0]:span[1]]
    return (new[:span[0]] + user + new[span[1]:]).encode("utf-8", errors="surrogateescape")
