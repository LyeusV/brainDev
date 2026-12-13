"""Small capture window for `brain capture --ask` (the hotkey): what will be captured, warnings, a one-line
note ("why I saved this", so the AI knows later), Save / Cancel.

Keys: Enter or Ctrl+Enter = Save (Enter on a focused button presses that button); Esc = Cancel; Ctrl+X = Cancel only when no text is selected in the note
field (with a selection it cuts, as usual). The key logic (keyAction) and the preview have no tkinter in them,
so they are tested without a window. No tkinter or no display: ask() raises Unavailable and the caller asks in
the console instead.
"""

from pathlib import Path

SAVE, CANCEL, INVOKE = "save", "cancel", "invoke"
PREVIEW_CHARS = 600
HINT = "Enter: save    Esc or Ctrl+X: cancel"


class Unavailable(Exception):
    """No tkinter or no display."""


def keyAction(keysym: str, ctrl: bool, hasSelection: bool, onButton: bool = False) -> str | None:
    """SAVE, CANCEL, INVOKE (press the focused button) or None (the key does its usual job)."""
    key = keysym.lower()
    if key == "escape":
        return CANCEL
    if key in ("return", "kp_enter"):
        return INVOKE if onButton else SAVE
    if ctrl and key == "x" and not hasSelection:
        return CANCEL
    return None


def preview(values: list[str], limit: int = PREVIEW_CHARS) -> str:
    """What will be captured, shortened: several files one per line."""
    text = "\n".join(v.strip() for v in values)
    return text if len(text) <= limit else text[:limit].rstrip() + f" ... ({len(text)} characters)"


def ask(previewText: str, warns: list[str], inbox: Path) -> str | None:
    """Show the window; the note (maybe empty) on Save, None on Cancel or close."""
    try:
        import tkinter as tk
    except ImportError as e:
        raise Unavailable(str(e))
    try:
        root = tk.Tk()
    except tk.TclError as e:
        raise Unavailable(str(e))
    result = {"note": None}

    root.title("brain capture")
    root.attributes("-topmost", True)
    root.resizable(True, False)
    frame = tk.Frame(root, padx=10, pady=8)
    frame.pack(fill="both", expand=True)
    tk.Label(frame, text=f"Capture to {inbox}:", anchor="w").pack(fill="x")
    lines = min(8, previewText.count("\n") + 1 + len(previewText) // 70)
    box = tk.Text(frame, height=max(2, lines), width=70, wrap="word", relief="flat", background="#f2f2f2")
    box.insert("1.0", previewText)
    box.configure(state="disabled")
    box.pack(fill="x", pady=(2, 6))
    for w in warns:
        tk.Label(frame, text=f"Warning: {w}", fg="#b00020", anchor="w", justify="left", wraplength=520).pack(fill="x")
    tk.Label(frame, text="Why are you saving this? (optional, helps the AI later)", anchor="w").pack(fill="x", pady=(6, 0))
    note = tk.Entry(frame, width=70)
    note.pack(fill="x", pady=(2, 6))
    buttons = tk.Frame(frame)
    buttons.pack(fill="x")
    tk.Label(buttons, text=HINT, fg="#666666").pack(side="left")

    def finish(action: str) -> None:
        if action == SAVE:
            result["note"] = note.get().strip()
        root.destroy()

    def onKey(event):
        ctrl = bool(event.state & 0x4)
        if event.widget is note and event.keysym.lower() == "x" and ctrl and not getattr(event, "noteLevel", False):
            return None  # the note field's own binding decided already (cut or cancel)
        selected = event.widget is note and note.selection_present()
        action = keyAction(event.keysym, ctrl, selected, isinstance(event.widget, tk.Button))
        if action == INVOKE:
            event.widget.invoke()  # Enter on Cancel cancels, on Save saves
            return "break"
        if action:
            finish(action)
            return "break"
        return None

    def onNoteCtrlX(event):
        event.noteLevel = True  # runs before the Entry's own cut
        return onKey(event)

    tk.Button(buttons, text="Cancel", width=10, command=lambda: finish(CANCEL)).pack(side="right")
    tk.Button(buttons, text="Save", width=10, command=lambda: finish(SAVE)).pack(side="right", padx=6)
    for seq in ("<Escape>", "<Return>", "<KP_Enter>", "<Control-Return>", "<Control-x>", "<Control-X>"):
        root.bind(seq, onKey)  # root's tag is in every widget's bindtags, after the widget class
    for seq in ("<Control-x>", "<Control-X>"):
        note.bind(seq, onNoteCtrlX)
    root.protocol("WM_DELETE_WINDOW", lambda: finish(CANCEL))
    root.lift()
    root.after(50, lambda: (root.focus_force(), note.focus_set()))
    root.mainloop()
    return result["note"]
