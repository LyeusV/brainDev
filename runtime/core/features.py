"""Parts of brain the user switches on and off: `brain feature on|off|list <name>`. Off (the default, but for DEFAULT_ON): no command of the
agents, no panel, no /api/ address, nothing in the background, no trace outside the brain (K20). What each is for: core/parts.py.

Each lives in a folder of its own, runtime/<name>/ with feature.py, and the page's part in web/src/features/<name>/. Without the
folder the feature is not there and the rest works. feature.py names:
  SCOPE    "brain" (the choice is in settings.json, so every machine of the brain has it) or "machine" (this computer only)
  PANELS   {panel name: module}: served by the web page in server mode while the feature is on (web/app.py); LOCAL: by `brain web` too
  LINKS    a module whose ACTIONS a connected computer may ask (devices/link.py)
  elsewhere(brain)             optional, SCOPE "machine": it is on at another computer, so the server shows its panels
  unused(brain)                optional: the server drops what it kept for it
  problems(brain)              optional: lines for brain doctor while it is on
  refuse(brain), note(brain)   optional: why it cannot be switched on here; a line for the user afterwards
  HOOKS    {agent: {hook event: matcher}}: hooks/asks.py runs on them while the feature is on (clients/agents.py)
  switched(brain, on)          optional: what has to be made or taken away on this machine (follow(): also when the choice came by sync);
                               returns the places where that could not be done now
  and what others call through call(): notify.turnEnd ..."""

import hashlib
import importlib
import json
import sys
import time
from pathlib import Path

from core import fsUtil, hookSafe, paths, settings

NAMES = ("notify", "panel", "agent")
DEFAULT_ON = ("panel",)  # on until the user switches it off
KEY = "features"
NEEDS = {"notify": ("devices",), "agent": ("devices",)}  # folders a part cannot do without
AGAIN = 3600  # seconds until a project that could not be changed is tried again


class Unsure(Exception):
    """The file with the choice is there and cannot be read now: that is not "off"."""


def there(name: str) -> bool:
    return name in NAMES and all((paths.RUNTIME / f).is_file() for f in (f"{name}/feature.py", *(f"{n}/__init__.py" for n in NEEDS.get(name, ()))))


def module(name: str):
    return importlib.import_module(f"{name}.feature")


def machineFile(brain: Path) -> Path:
    key = hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return paths.DATA_DIR / "features" / f"{key}.json"


def chosen(brain: Path, scope: str, now: dict | None = None) -> dict:
    """now: settings.json when it is read already."""
    if scope == "brain":
        read = settings.load(brain) if now is None else now
        if read is None:
            raise Unsure(settings.FILE)
        found = read.get(KEY)
    else:
        try:
            found = json.loads(fsUtil.currentBytes(machineFile(brain)) or b"null")
        except (OSError, ValueError):
            raise Unsure(str(machineFile(brain))) from None
    return {**(dict.fromkeys(DEFAULT_ON, True) if scope == "brain" else {}), **(found if isinstance(found, dict) else {})}


def isOn(brain: Path, name: str, now: dict | None = None) -> bool:
    try:
        return there(name) and chosen(brain, module(name).SCOPE, now).get(name) is True
    except Exception:  # a part that is half there must not stop the rest
        return False


def isOff(brain: Path, name: str) -> bool:
    """For who stops or deletes something: False when the choice cannot be read now."""
    now = settings.load(brain)
    if now is None:
        return False
    try:
        return not there(name) or chosen(brain, module(name).SCOPE, now).get(name) is not True
    except Unsure:
        return False


def on(brain: Path) -> list[str]:
    return [n for n in NAMES if isOn(brain, n)]


def switch(brain: Path, name: str, value: bool) -> list[str]:
    scope = module(name).SCOPE
    try:
        was = chosen(brain, scope)
    except Unsure:  # damaged: made new; held: the write below says so
        was = {}
    now = {**was, name: value}
    now = {k: v for k, v in now.items() if v != (k in DEFAULT_ON)}  # only what is not as it comes
    if scope == "brain":
        settings.put(brain, KEY, now or None)
    else:
        fsUtil.atomicWrite(machineFile(brain), json.dumps(now) + "\n")
        if not now:
            fsUtil.unlink(machineFile(brain))
    return follow(brain)


def followed(brain: Path) -> Path:
    return machineFile(brain).with_suffix(".done.json")


def follow(brain: Path) -> list[str]:
    """What the switched features need on this machine (hook files). Also after sync brought the choice of another machine: at session
    start and in the sync service. A look at two small files when nothing changed. Returns the projects that are left: tried again
    every hour."""
    read = settings.load(brain)
    try:
        chosen(brain, "machine")
    except Unsure:
        read = None
    if read is None:  # not to be read now is not "off"
        return []
    names = [n for n in NAMES if there(n) and hasattr(module(n), "switched")]
    now, file = [n for n in names if isOn(brain, n, read)], followed(brain)
    try:
        done = json.loads(fsUtil.readText(file))
        was, left, at = done["on"], done["left"], done["at"]
    except FileNotFoundError:
        was, left, at = [], [], 0
    except (OSError, ValueError, KeyError, TypeError):
        was, left, at = None, [], 0
    if now == was and not (left and not 0 <= time.time() - at < AGAIN):
        return left
    fsUtil.atomicWrite(file, "{}\n")  # cut off in between: all of it again
    left = []
    for name in names:
        if (now == was or was is None or (name in now) != (name in was)):
            try:
                left += module(name).switched(Path(brain), name in now) or []
            except Exception as e:  # noqa: BLE001  tried again in an hour, not at every look
                hookSafe.record(f"{name}.switched", e)
                left.append(str(brain))
    if now or left:
        fsUtil.atomicWrite(file, json.dumps({"on": now, "left": left, "at": time.time()}) + "\n")
    else:
        fsUtil.unlink(file)
    return left


def hooks(brain: Path, agent: str) -> dict:
    """{hook event: matcher} the switched-on features want of an agent."""
    try:
        return {e: m for name in on(brain) for e, m in getattr(module(name), "HOOKS", {}).get(agent, {}).items()}
    except Exception:
        return {}


def hookEvents(agent: str) -> set:
    """All events that some feature may want: those not wanted now are taken out."""
    return {e for name in NAMES if there(name) for e in getattr(module(name), "HOOKS", {}).get(agent, {})}


def shown(brain: Path) -> list[str]:
    """What the page of the server has: also a part that is on at another computer only."""
    def there_(name: str) -> bool:
        try:
            return there(name) and hasattr(module(name), "elsewhere") and module(name).elsewhere(brain)
        except Exception:
            return False
    return [n for n in NAMES if isOn(brain, n) or there_(n)]


def dropUnused(brain: Path) -> None:
    """On the server, now and then: what it kept for a part that is off everywhere."""
    if settings.load(brain) is None or any(isOn(brain, n) == isOff(brain, n) for n in NAMES):  # not to be read now
        return
    there_ = shown(brain)
    for name in NAMES:
        if name not in there_ and there(name) and hasattr(module(name), "unused"):
            try:
                module(name).unused(Path(brain))
            except Exception as e:  # noqa: BLE001
                hookSafe.record(f"{name}.unused", e)


def links(brain: Path) -> dict:
    """{action: function} of the switched-on parts for the connected computers."""
    out = {}
    for name in shown(brain):
        if where := getattr(module(name), "LINKS", ""):
            try:
                out.update(importlib.import_module(where).ACTIONS)
            except Exception as e:  # noqa: BLE001
                hookSafe.record(f"{name}.link", e)
    return out


def panels(brain: Path, server: bool = True) -> dict:
    """{name: module} of the panels that the switched-on features add to the web page. server False: `brain web` on this computer, only the
    parts that work there (LOCAL)."""
    out = {}
    for name in shown(brain) if server else on(brain):
        if not server and not getattr(module(name), "LOCAL", False):
            continue
        for panel, where in getattr(module(name), "PANELS", {}).items():
            try:
                out[panel] = importlib.import_module(where)
            except Exception as e:  # noqa: BLE001  a part that is half there: the page goes on without it
                hookSafe.record(f"{name}.{panel}", e)
    return out


def call(brain: Path, name: str, func: str, *args, **kw):
    """module(name).func(brain, ...) when the feature is on; None when it is off, not there, or fails (never breaks the caller)."""
    try:
        return getattr(module(name), func)(Path(brain), *args, **kw) if isOn(brain, name) else None
    except Exception as e:
        if hookSafe.enabled("BRAIN_HOOK_RAISE"):
            raise
        hookSafe.record(f"{name}.{func}", e)
        return None


def run(brain: Path, action: str, name: str | None) -> int:
    """brain feature list | on <name> | off <name>"""
    if action == "list":
        from core import parts  # noqa: PLC0415
        for n, (_, on_, off_, texts) in parts.PARTS.items():
            if parts.known(n):
                now = parts.isOn(brain, n)
                print(f"{n:<7} {'on ' if now else 'off'}  {texts['en'][1]}\n{'':<13}{'the whole brain, synced' if parts.scope(n) == 'brain' else 'this computer only'} · {'off' if now else 'on'}: {off_ if now else on_}")
        return 0
    if not name or not there(name):
        print(f"error: name a feature: {', '.join(n for n in NAMES if there(n))}", file=sys.stderr)
        return 1
    want = action == "on"
    if isOn(brain, name) == want:
        print(f"{name}: already {action}")
        return 0
    if want and (why := getattr(module(name), "refuse", lambda _: "")(brain)):
        print(f"error: {why}", file=sys.stderr)
        return 1
    try:
        left = switch(brain, name, want)
    except settings.SettingsError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"{name}: {action}")
    for place in left:
        print(f"note: the agents' hooks in {place} could not be changed now (not there, read-only, tracked by git or damaged); tried again later")
    if want and getattr(module(name), "NEXT", ""):
        print(module(name).NEXT)
    if want and (note := getattr(module(name), "note", lambda _: "")(brain)):
        print(note)
    return 0
