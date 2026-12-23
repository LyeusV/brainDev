"""The loss brake (sync/guard.py): random notes are moved, renamed, merged into another, shortened or deleted beside new
ones; it must name exactly the deleted ones."""

import random
from unittest import mock

from tests.fuzz.common import WORDS

from sync import guard

HEAD = "---\ntype: task\nstatus: {}\ncreated: 2026-12-{:02d}\n---\n"
RELATED = "\n<!-- brain:related start: written by brain, edits here are replaced -->\n## Related\n- [[{}]]\n<!-- brain:related end -->\n"


def note(r: random.Random) -> str:
    lines = [f"# {r.choice(WORDS)} {r.randrange(9999)}", "", *(["Project: [[shop]]", ""] if r.random() < .6 else []), "## Notes"]
    lines += [f"- {r.choice(WORDS)} {r.choice(WORDS)} {r.randrange(9999)}" for _ in range(r.randrange(6))]
    return HEAD.format(r.choice(["inbox", "done"]), r.randrange(1, 28)) + "\n".join(lines) + "\n" \
        + (RELATED.format(f"n{r.randrange(9)}") if r.random() < .5 else "")


def run(seed: int) -> str | None:
    r, blobs = random.Random(seed), {}

    def blob(text: str) -> tuple[str, str]:
        sha = str(len(blobs))
        blobs[sha] = text.encode()
        return "100644", sha

    def textOf(entry: tuple[str, str]) -> str:
        return blobs[entry[1]].decode()

    names = [f"task-2026-12-{10 + i}" if i % 2 else f"t{i}" for i in range(r.randrange(2, 9))]
    before = {f"tasks/{n}.md": blob(note(r)) for n in names}
    after, deleted = dict(before), set()
    for path, entry in before.items():
        name, act = path[6:], r.choice(["keep", "keep", "delete", "delete", "move", "merge", "moveEdit", "retitle"])
        if act == "keep" or act == "retitle" and not name.startswith("task-"):
            continue
        del after[path]
        if act == "delete":
            deleted.add(path)
        elif act == "move":
            after[f"projects/p/{name}"] = entry
        elif act == "retitle":  # another title and place, the same dated name
            after[f"projects/shop/{name}"] = blob("---\nx: 1\n---\n# quite another title\n\nProject: [[shop]]\n")
        elif act == "moveEdit":  # another place, status and block
            own = textOf(entry).replace("status: inbox", "status: active").split("\n<!-- brain:related")[0]
            after[f"projects/p/{name}"] = blob(own + "\n- one more\n" + RELATED.format("zz"))
        else:  # its text goes into another note
            big = textOf(after["knowledge/big.md"]) if "knowledge/big.md" in after else ""
            after["knowledge/big.md"] = blob("# big\n\n" + big + "\n" + textOf(entry).split("---\n", 2)[2].split("\n<!--")[0])
    for i in range(r.randrange(3)):
        after[f"tasks/new{i}.md"] = blob(note(r))
    with mock.patch.object(guard.tree, "blobs", lambda _, shas: {x: blobs[x] for x in shas}):
        lost = set(guard.lost("", before, after))
    return None if lost == deleted else f"named without a reason: {sorted(lost - deleted)}, missed: {sorted(deleted - lost)}"
