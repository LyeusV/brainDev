"""The hotkey listener (Windows, decision 2026-12-17: a background program for speed): `brain hotkey run`.

One small pythonw process per logon session. It registers the key with RegisterHotKey (no keyboard hook) and keeps
a hidden, ready Tk window; a press reads the window in front and the clipboard, then shows the window at once.
Stopped by a named event (`brain hotkey off`), never restarted by itself. Its status line and errors go to the data
folder (captureListener.status, captureListener.log: losable, K6).
"""

import ctypes
import queue
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from capture import window
from core import paths

EVENT = "Local\\brainCaptureListener"  # exists while a listener runs; set = stop
STATUS = "captureListener.status"
LOG = "captureListener.log"
MOD_ALT, MOD_CTRL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
WM_HOTKEY, WM_QUIT, WM_CLIPBOARDUPDATE = 0x0312, 0x0012, 0x031D


def keyCode(spec: str) -> tuple[int, int]:
    """'ctrl+alt+b' -> (modifiers, virtual key). Letters, digits and F1-F24; at least one of ctrl/alt/shift."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(f"bad key {spec!r}; use something like ctrl+alt+b")
    mods = MOD_NOREPEAT
    for p in parts[:-1]:
        bit = {"ctrl": MOD_CTRL, "control": MOD_CTRL, "alt": MOD_ALT, "shift": MOD_SHIFT}.get(p)
        if bit is None:
            raise ValueError(f"bad key {spec!r}: {p!r} is not ctrl, alt or shift")
        mods |= bit
    key = parts[-1]
    if len(key) == 1 and key.isascii() and key.isalnum():
        return mods, ord(key.upper())
    if key[:1] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return mods, 0x70 + int(key[1:]) - 1
    raise ValueError(f"bad key {spec!r}: the last part must be a letter, a digit or F1-F24")


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateEventW.restype, k.CreateEventW.argtypes = wintypes.HANDLE, [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL,
                                                                        wintypes.LPCWSTR]
    k.OpenEventW.restype, k.OpenEventW.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.SetEvent.argtypes = [wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.GetCurrentThreadId.restype = wintypes.DWORD
    return k


def running() -> bool:
    k = _kernel()
    handle = k.OpenEventW(0x00100000, False, EVENT)  # SYNCHRONIZE
    if handle:
        k.CloseHandle(handle)
        return True
    return False


def stop(wait: float = 5.0) -> bool:
    """Ask the running listener to stop; True when none runs any more."""
    k = _kernel()
    handle = k.OpenEventW(0x0002, False, EVENT)  # EVENT_MODIFY_STATE
    if not handle:
        return True
    k.SetEvent(handle)
    k.CloseHandle(handle)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not running():
            return True
        time.sleep(0.05)
    return False


def writeStatus(text: str) -> None:
    try:
        paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (paths.DATA_DIR / STATUS).write_text(text, encoding="utf-8")
        if text.startswith("error"):
            with open(paths.DATA_DIR / LOG, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%Y-%m-%d %H:%M} {text}\n")
    except OSError:
        pass


def readStatus() -> str:
    try:
        return (paths.DATA_DIR / STATUS).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def watchClipboard(user) -> int | None:
    """Ask Windows to post WM_CLIPBOARDUPDATE to this thread at each copy (a window nobody sees receives it)."""
    user.CreateWindowExW.restype = wintypes.HWND
    user.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user.AddClipboardFormatListener.argtypes = user.RemoveClipboardFormatListener.argtypes = user.DestroyWindow.argtypes = [wintypes.HWND]
    ear = user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, wintypes.HWND(-3), None, None, None)  # HWND_MESSAGE
    if ear and not user.AddClipboardFormatListener(ear):
        user.DestroyWindow(ear)
        return None
    return ear


def run(brain: Path, spec: str) -> int:
    """The listener's main loop (blocks). 0 on a normal stop or when one already runs, 1 when the key is taken."""
    import os
    import tkinter as tk
    mods, vk = keyCode(spec)
    k = _kernel()
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user.MsgWaitForMultipleObjects.restype = wintypes.DWORD
    user.MsgWaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL,
                                               wintypes.DWORD, wintypes.DWORD]
    user.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
                                  wintypes.UINT]
    event = k.CreateEventW(None, True, False, EVENT)
    if not event:
        writeStatus(f"error: cannot create the listener event (Windows error {ctypes.get_last_error()})")
        return 1
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS: another listener runs
        k.CloseHandle(event)
        return 0
    window.winApi.dpiUnaware()
    root = tk.Tk()
    root.withdraw()
    popup = window.Popup(root, brain, warm=True)
    popup.warmUp()
    presses: queue.Queue = queue.Queue()
    result = {"code": 0}

    def pressed(_event=None):
        try:
            got = presses.get_nowait()
        except queue.Empty:
            return
        if popup.isOpen:
            popup.close()
            return
        context, clip, fresh = got
        popup.open(context, clip, fresh)

    def finish(_event=None):
        root.quit()
    root.bind("<<BrainHotkey>>", pressed)
    root.bind("<<BrainStop>>", finish)

    def listen():
        if not user.RegisterHotKey(None, 1, mods, vk):
            writeStatus(f"error: the key {spec} is taken by another program (Windows error "
                        f"{ctypes.get_last_error()}); choose another: brain hotkey on --key ctrl+alt+n")
            result["code"] = 1
            root.event_generate("<<BrainStop>>", when="tail")
            return
        writeStatus(f"ready {os.getpid()} {spec} {brain}")
        handles = (wintypes.HANDLE * 1)(event)
        msg = wintypes.MSG()
        ear = watchClipboard(user)
        copied = (window.winApi.clipboardSequence(), time.monotonic()) if ear else None  # what is there now, and since when
        try:
            while True:
                woke = user.MsgWaitForMultipleObjects(1, handles, False, 0xFFFFFFFF, 0x04FF)
                if woke != 1:  # 0: stop asked; anything else: an error, never spin on it
                    break
                quit = False
                while user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == WM_QUIT:
                        quit = True
                    elif msg.message == WM_CLIPBOARDUPDATE:
                        copied = (window.winApi.clipboardSequence(), time.monotonic())
                    elif msg.message == WM_HOTKEY:
                        try:
                            presses.put(window.gather(copied))
                            root.event_generate("<<BrainHotkey>>", when="tail")
                        except Exception as e:  # a failed read must not end the listener
                            writeStatus(f"ready {os.getpid()} {spec} {brain} (last press failed: {e})")
                if quit:
                    break
        finally:
            user.UnregisterHotKey(None, 1)
            if ear:
                user.RemoveClipboardFormatListener(ear)
                user.DestroyWindow(ear)
            try:
                root.event_generate("<<BrainStop>>", when="tail")
            except Exception:
                pass

    root.after(0, lambda: threading.Thread(target=listen, name="hotkey", daemon=True).start())
    try:
        root.mainloop()
    finally:
        k.CloseHandle(event)
        if result["code"] == 0:
            writeStatus("stopped")
    return result["code"]
