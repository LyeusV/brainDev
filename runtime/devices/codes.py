"""`brain device add|list|remove`: which phones and browsers may give this computer's agents work. The code shown here is typed on
the device once. It never travels: the device sends HMAC(PBKDF2(code), its public key), which only somebody who saw this
terminal can make, and this computer, not the server, says yes or no: what the server keeps or sends approves nothing. (The page
itself does come from the server: one that was taken over could show a page that gives the typed code away.)"""

import hashlib
import hmac
import secrets
import time
from pathlib import Path

from core import lock
from devices import connect

LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0 O 1 I L
LENGTH = 8
LIFE = 600  # seconds a code is good
TRIES, LOCK = 5, 900  # so many wrong codes: no new try for 15 minutes
ROUNDS = 200_000
UNUSED = 30 * 86400  # an approval that nobody used for so long ends


def newCode() -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(LENGTH))


def proof(code: str, machine: str, pub: str, nonce: str) -> str:
    """The same as web/src/features/devices/device.ts. nonce: new for each try, so no table of codes can be made before."""
    key = hashlib.pbkdf2_hmac("sha256", code.encode(), f"brain-device|{machine}|{nonce}".encode(), ROUNDS)
    return hmac.new(key, pub.encode(), hashlib.sha256).hexdigest()


def written(conn: dict | None) -> dict:
    """{device id: {pub, name, since, used}} as the connection has them, also those that ended."""
    found = (conn or {}).get("approved")
    return {k: d for k, d in found.items() if isinstance(d, dict)} if isinstance(found, dict) else {}


def approved(brain: Path, now: float | None = None, conn: dict | None = None) -> dict:
    """Those of this computer without the ones nobody used. conn: its connection, read already."""
    now = now or time.time()
    return {k: d for k, d in written(conn or connect.read(brain)).items() if now - d.get("used", 0) < UNUSED}


def save(brain: Path, change) -> None:
    with lock.held(brain, "connect", 10):
        conn = connect.read(brain)
        if conn is not None:
            conn["approved"] = written(conn)  # one that ended stays there: a clock that jumps for a moment must not delete them all
            change(conn)
            connect.write(brain, conn)


def forget(brain: Path, ident: str) -> None:
    save(brain, lambda c: c["approved"].pop(ident, None))


def judge(brain: Path, conn: dict, code: str, attempt: dict, now: float | None = None) -> str:
    """ok, wrong or locked; writes it down."""
    from devices import panel  # noqa: PLC0415
    now = now or time.time()
    pub, ident = attempt.get("pub"), attempt.get("device")
    try:
        real = isinstance(pub, str) and panel.idOf(pub) == ident
    except ValueError:
        real = False
    if real and hmac.compare_digest(proof(code, conn["machine"], pub, str(attempt.get("nonce"))).encode(), str(attempt.get("proof")).encode()):
        entry = {"pub": pub, "name": panel.text(attempt.get("name")) or "?", "since": now, "used": int(now)}
        save(brain, lambda c: (c["approved"].update({ident: entry}), c.pop("wrong", None), c.pop("lockedUntil", None)))
        return "ok"
    out = []

    def count(c: dict) -> None:
        c["wrong"] = c.get("wrong", 0) + 1
        if c["wrong"] >= TRIES:
            c["lockedUntil"] = int(now + LOCK)
            c.pop("wrong")
            out.append("locked")
    save(brain, count)
    return out[0] if out else "wrong"


def lockedFor(conn: dict, now: float | None = None) -> int:
    return max(0, int(conn.get("lockedUntil", 0) - (now or time.time())))


def add(brain: Path) -> int:
    from devices import panel  # noqa: PLC0415
    conn = connect.read(brain)
    if not conn:
        print("not connected yet: brain connect <https address of your brain's page>")
        return 1
    if left := lockedFor(conn):
        print(f"locked after {TRIES} wrong codes: try again in {left // 60 + 1} min")
        return 1
    from core import features  # noqa: PLC0415
    if not features.isOn(brain, "agent"):
        print("Note: an approval is for giving this computer's agents work from the phone, and that is off here (brain feature on agent). Notifications work without it.")
    code, end, this = newCode(), time.monotonic() + LIFE, {"run": secrets.token_hex(8), "new": True}
    print(f"Code: {code[:4]}-{code[4:]}\nOn the phone: Settings > Devices > {conn['name']}, type it there. It is good for "
          f"{LIFE // 60} minutes; Ctrl+C stops.", flush=True)
    try:
        while time.monotonic() < end:
            try:
                attempts = connect.told(brain, connect.ask(conn, "codes", this)).get("attempts", [])
            except connect.LinkError as e:
                if e.code == "replaced":
                    print("brain device add was started again somewhere else; this code is not used any more")
                    return 1
                if e.code != "offline":
                    print(f"error: {connect.why(e, conn)}")
                    return 1
                time.sleep(3)
                continue
            this.pop("new", None)
            for a in attempts:
                state = judge(brain, conn, code, a)
                until = (connect.read(brain) or {}).get("lockedUntil", 0)
                send(conn, "verdict", {"attempt": a["attempt"], "state": state, **({"until": until} if state == "locked" else {})})
                if state == "ok":
                    try:
                        connect.hello(brain, connect.read(brain) or conn)  # the server lists it, also when it was started again just now
                    except connect.LinkError:
                        pass
                    print(f"approved: {panel.text(a.get('name'))}")
                    return 0
                print("wrong code" + (f"; locked for {LOCK // 60} minutes" if state == "locked" else ", try again"), flush=True)
                if state == "locked":
                    return 1
        print("the code is too old now; run brain device add again")
        return 1
    except KeyboardInterrupt:
        print("\nstopped")
        return 1
    finally:
        send(conn, "codes", {"open": False, "run": this["run"]}, 1)


def send(conn: dict, action: str, body: dict, tries: int = 5) -> None:
    for n in range(tries):
        try:
            connect.ask(conn, action, body)
            return
        except connect.LinkError as e:
            if e.code != "offline" or n == tries - 1:
                return
            time.sleep(1 + n)


def run(brain: Path, action: str, name: str | None) -> int:
    if action == "add":
        return add(brain)
    found = approved(brain)
    if action == "remove":
        gone = [k for k, d in found.items() if name and name in (k, d["name"])]
        if len(gone) != 1:
            print("error: which one? brain device remove <name or id>, brain device list shows them" if not name else "error: no such device" if not gone else "error: several have this name, give the id")
            return 1
        forget(brain, gone[0])
        try:
            connect.hello(brain, connect.read(brain))
        except connect.LinkError:
            pass  # the page hears it at the next contact
        print("removed; it can give this computer no work any more")
        return 0
    for k, d in found.items():
        print(f"{d['name']}  approved {time.strftime('%Y-%m-%d', time.localtime(d['since']))}, last used "
              f"{time.strftime('%Y-%m-%d', time.localtime(d['used']))}  ({k})")
    if not found:
        print("no approved device: brain device add")
    return 0
