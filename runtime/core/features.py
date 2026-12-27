"""Parts of brain the user switches on: `brain feature on|off|list <name>`. Off (the default): no command of the agents, no
panel, no /api/ address, nothing in the background, no trace outside the brain (K20).

Each lives in a folder of its own, runtime/<name>/ with feature.py, and the page's part in web/src/features/<name>/. Without the
folder the feature is not there and the rest works. feature.py names:
  SCOPE    "brain" (the choice is in settings.json, so every machine of the brain has it) or "machine" (this computer only)
  HELP     one line for the list
  PANELS   {panel name: module}: served by the web page in server mode while the feature is on (web/app.py)
  HOOKS    {agent: {hook event: matcher}}: hooks/asks.py runs on them while the feature is on (clients/agents.py)
  switched(brain, on)          optional: what has to be made or taken away on this machine (follow(): also when the choice came by sync)
  and what others call through call(): notify.turnEnd ..."""

import hashlib
import importlib
import json
import sys
from pathlib import Path

from core import fsUtil, hookSafe, paths, settings

NAMES = ("notify", "panel", "agent")
KEY = "features"


def there(name: str) -> bool:
    return name in NAMES and (paths.RUNTIME / name / "feature.py").is_file()


def module(name: str):
    return importlib.import_module(f"{name}.feature")


def machineFile(brain: Path) -> Path:
    key = hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return paths.DATA_DIR / "features" / f"{key}.json"


def chosen(brain: Path, scope: str) -> dict:
    if scope == "brain":
        found = settings.read(brain).get(KEY)
    else:
        try:
            found = json.loads(fsUtil.readText(machineFile(brain)))
        except (OSError, ValueError):
            found = None
    return found if isinstance(found, dict) else {}


def isOn(brain: Path, name: str) -> bool:
    try:
        return there(name) and chosen(brain, module(name).SCOPE).get(name) is True
    except Exception:  # a part that is half there must not stop the rest
        return False


def on(brain: Path) -> list[str]:
    return [n for n in NAMES if isOn(brain, n)]


def switch(brain: Path, name: str, value: bool) -> None:
    scope = module(name).SCOPE
    now = {**chosen(brain, scope), name: value}
    now = {k: v for k, v in now.items() if v}
    if scope == "brain":
        settings.put(brain, KEY, now or None)
    else:
        fsUtil.atomicWrite(machineFile(brain), json.dumps(now) + "\n")
        if not now:
            fsUtil.unlink(machineFile(brain))
    follow(brain)


def followed(brain: Path) -> Path:
    return machineFile(brain).with_suffix(".done.json")


def follow(brain: Path) -> None:
    """What the switched features need on this machine (hook files). Also after sync brought the choice of another machine: at session
    start and in the sync service. A look at two small files when nothing changed."""
    now = on(brain)
    try:
        was = json.loads(fsUtil.readText(followed(brain)))
    except (OSError, ValueError):
        was = []
    if now == was:
        return
    for name in NAMES:
        if (name in now) != (name in was) and there(name) and hasattr(module(name), "switched"):
            module(name).switched(Path(brain), name in now)
    if now:
        fsUtil.atomicWrite(followed(brain), json.dumps(now) + "\n")
    else:
        fsUtil.unlink(followed(brain))


def hooks(brain: Path, agent: str) -> dict:
    """{hook event: matcher} the switched-on features want of an agent."""
    try:
        return {e: m for name in on(brain) for e, m in getattr(module(name), "HOOKS", {}).get(agent, {}).items()}
    except Exception:
        return {}


def hookEvents(agent: str) -> set:
    """All events that some feature may want: those not wanted now are taken out."""
    return {e for name in NAMES if there(name) for e in getattr(module(name), "HOOKS", {}).get(agent, {})}


def panels(brain: Path) -> dict:
    """{name: module} of the panels that the switched-on features add to the web page."""
    out = {}
    for name in on(brain):
        for panel, where in getattr(module(name), "PANELS", {}).items():
            out[panel] = importlib.import_module(where)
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
        for n in NAMES:
            if there(n):
                m = module(n)
                print(f"{n:<8} {'on ' if isOn(brain, n) else 'off'}  {m.HELP} ({'whole brain, synced' if m.SCOPE == 'brain' else 'this computer only'})")
        return 0
    if not name or not there(name):
        print(f"error: name a feature: {', '.join(n for n in NAMES if there(n))}", file=sys.stderr)
        return 1
    want = action == "on"
    if isOn(brain, name) == want:
        print(f"{name}: already {action}")
        return 0
    try:
        switch(brain, name, want)
    except settings.SettingsError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"{name}: {action}")
    if want and getattr(module(name), "NEXT", ""):
        print(module(name).NEXT)
    return 0
