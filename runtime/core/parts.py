"""Everything of brain that goes on and off, in one list: `brain feature list`, the Settings screen, the screen of a part that is off and the
table in the README (tests/suite/core/testParts.py compares it) all say what stands here."""

import sys
from pathlib import Path

from core import features, paths

# name: (default on, on, off, {language: (title, what it is for)}); in this order everywhere
PARTS = {
    "path": (True, "brain path on", "brain path off", {
        "en": ("The short `brain` command", "`brain doctor`, `brain update` ... work in every terminal"),
        "tr": ("Kısa `brain` komutu", "`brain doctor`, `brain update` ... her terminalde çalışır")}),
    "recall": (True, "brain recall on", "brain recall off", {
        "en": ("Recall", "with each message the agent gets up to 3 notes that fit it"),
        "tr": ("Hatırlama (recall)", "her mesajda ajana ona uyan en çok 3 not verilir")}),
    "notice": (True, "brain update --notice on", "brain update --notice off", {
        "en": ("New version notice", "every few hours a look for a new version; the agent and the page tell you when there is one"),
        "tr": ("Yeni sürüm bildirimi", "birkaç saatte bir yeni sürüme bakılır; varsa ajan ve sayfa söyler")}),
    "panel": (True, "brain feature on panel", "brain feature off panel", {
        "en": ("Your own panel", "a screen you arrange yourself: day flow, reminders, weekly programme, tables, calendar"),
        "tr": ("Kendi panelin", "kendin düzenlediğin ekran: gün akışı, hatırlatmalar, haftalık program, tablolar, takvim")}),
    "notify": (False, "brain feature on notify", "brain feature off notify", {
        "en": ("Notifications (whole brain)", "your phone tells you when an agent is done or asks, and of the reminders in your panel and plans; needs the web page on a server"),
        "tr": ("Bildirimler (bütün beyin)", "ajan işini bitirince ya da sorunca, paneldeki ve plandaki hatırlatmaların zamanı gelince telefonuna haber gelir; sayfanın sunucuda olması gerekir")}),
    "agent": (False, "brain feature on agent", "brain feature off agent", {
        "en": ("Agents from the phone", "gives Claude Code, Codex and Antigravity on your own computers work from the page; needs the web page on a server"),
        "tr": ("Telefondan ajanlar", "kendi bilgisayarlarındaki Claude Code, Codex ve Antigravity'ye sayfadan iş verir; sayfanın sunucuda olması gerekir")}),
    "sync": (False, "brain sync init <repo>", "brain sync off", {
        "en": ("Sync", "keeps your computers and the server the same over your own private GitHub repo"),
        "tr": ("Eşitleme", "bilgisayarlarını ve sunucunu kendi özel GitHub depon üzerinden aynı tutar")}),
    "drive": (False, "brain sync drive set <remote:folder>", "brain sync drive off", {
        "en": ("Drive backup", "a copy of the brain in Google Drive (rclone)"),
        "tr": ("Drive yedeği", "beynin bir kopyası Google Drive'da (rclone)")}),
    "hotkey": (False, "brain hotkey on", "brain hotkey off", {
        "en": ("Capture key", "Ctrl+Alt+B keeps a link, a text or a picture from anywhere (Windows)"),
        "tr": ("Yakalama tuşu", "Ctrl+Alt+B her yerden bağlantı, metin ya da resim saklar (Windows)")}),
}


def scope(name: str) -> str:
    """"brain": the choice goes with the brain to every computer; "machine": each computer has its own."""
    return features.module(name).SCOPE if name in features.NAMES else "machine"


def known(name: str) -> bool:
    return features.there(name) if name in features.NAMES else name != "hotkey" or sys.platform == "win32"


def isOn(brain: Path, name: str) -> bool:
    """On this computer."""
    if name in features.NAMES:
        return features.isOn(brain, name)
    if name == "path":
        from install import pathSetup  # noqa: PLC0415
        return pathSetup.isOn(Path(brain).resolve() / paths.RUNTIME_DIR)
    if name == "recall":
        from context import recall  # noqa: PLC0415
        return recall.enabled()
    if name == "notice":
        from install import update  # noqa: PLC0415
        return not update.loadState().get("noticeOff")
    if name == "hotkey":
        from capture import hotkey  # noqa: PLC0415
        return hotkey.isOn(brain)
    from sync import sync  # noqa: PLC0415
    return sync.enabled(brain) and (name == "sync" or bool(sync.config(brain).get("drive")))


def list_(brain: Path, here: bool) -> list[dict]:
    """For the page. here: it runs on the user's own computer, so what is on per computer can be told; on a server it is not that of the
    user's computers. can: the page has a button for it."""
    out = []
    for name, (default, on, off, texts) in PARTS.items():
        if name in features.NAMES and not features.there(name) or here and not known(name):
            continue
        whole = scope(name) == "brain"
        try:
            if name == "agent" and not here:
                state = "agent" in features.shown(brain)
            else:
                state = isOn(brain, name) if here or whole else None
        except Exception:  # noqa: BLE001  one that cannot be asked now
            state = None
        out.append({"name": name, "on": state, "default": default, "whole": whole, "can": whole and name in features.NAMES, "how": on, "howOff": off, "texts": texts})
    return out
