"""Notifications, devices, the way of a computer to the server (0.33.0), against a real server on 127.0.0.1."""

import http.client
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock

from tests.helpers import DATA, ROOT, RUNTIME, run
from core import features, fsUtil, settings  # noqa: E402
from devices import codes, connect, link, p256, panel, store  # noqa: E402
from notify import cli, feature, hook, presence, push, sender  # noqa: E402
from web import access  # noqa: E402
from web.app import Request, Web  # noqa: E402
from web.panels.base import PanelError  # noqa: E402
from web.serve import Handler, bindSocket, makeServer  # noqa: E402
from web.store import Store  # noqa: E402

HOST = "brain.example.com"


class FakeAccess:
    host = HOST

    def identity(self, headers, _cookies):
        return "me@example.com" if headers.get("x-user") else None

    def service(self, headers):
        return "pc.access" if headers.get("CF-Access-Client-Secret") == "secret" else None


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.brain = Path(self.tmp.name).resolve() / "brain"
        (self.brain / "notes").mkdir(parents=True)
        for part in ("web", "connect", "notify", "features"):
            shutil.rmtree(Path(DATA.name) / "brain" / part, ignore_errors=True)
        link._told.clear(); panel.RUNS.clear(); panel.TRIES.clear()
        self.posts = []
        patch = mock.patch.object(push, "post", lambda url, key: self.posts.append(url) or self.status)
        patch.start(); self.addCleanup(patch.stop)
        self.status = 201
        settings.put(self.brain, "features", {"notify": True})
        self.web = Web(Store(self.brain), "1", access=FakeAccess(), port=0)

    def ask(self, method, path, body=None, headers=None):
        h = Message()
        raw = json.dumps(body).encode() if body is not None else b""
        base = {"Host": HOST, "X-User": "1", "CF-Connecting-IP": "9.9.9.9", "CF-IPCountry": "TR"}
        if method == "POST":
            base |= {"Origin": f"https://{HOST}", "Content-Type": "application/json", "Content-Length": str(len(raw)), "X-Brain-CSRF": self.web.csrfFor("me@example.com")}
        for k, v in {**base, **(headers or {})}.items():
            if v is not None:
                h[k] = v
        r = self.web.handle(Request(method, path, h, lambda n: raw))
        return r.status, json.loads(r.body or b"null") if "json" in r.headers["Content-Type"] else r.body

    def hello(self, key=None, name="Chrome · Android"):
        key = key or p256.newKey()
        csrf = self.web.csrfFor("me@example.com")
        status, out = self.ask("POST", "/api/devices/hello", {"pub": p256.publicOf(key), "name": name, "lang": "tr",
                                                             "sig": p256.b64(p256.sign(key, f"brain-hello|{csrf}|tr|{name}".encode()))})
        self.assertEqual(status, 200, out)
        return key, out["id"]

    def serve(self):
        """The same server on a real port, for connect.ask."""
        sock = bindSocket("127.0.0.1", 0)
        port = sock.getsockname()[1]
        self.web.gate.port = port
        srv = makeServer(self.web, sock)
        srv.RequestHandlerClass = type("H", (Handler,), {"web": self.web})
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        self.conn = {"url": f"http://127.0.0.1:{port}", "id": "pc.access", "secret": "secret", "machine": "ab" * 8, "name": "desk"}
        connect.write(self.brain, self.conn)

    def notices(self):
        return [(n["kind"], n["title"]) for n in store.read(self.brain)["notices"]]


class TestSwitch(Base):
    def testOffIsNotThere(self):
        self.assertIn("devices", self.ask("GET", "/api/status")[1]["panels"])
        settings.put(self.brain, "features", None)
        status, out = self.ask("GET", "/api/status")
        self.assertEqual([p for p in out["panels"] if p in ("devices", "notify")], [])
        for method, path in (("GET", "/api/devices"), ("GET", "/api/notify"), ("POST", "/api/devices/hello"), ("POST", "/api/notify/on")):
            self.assertEqual(self.ask(method, path, {} if method == "POST" else None)[0], 404, path)
        self.assertEqual(self.ask("POST", "/api/link/hello", {"machine": "ab" * 8}, {"Origin": None, "X-User": None, "CF-Access-Client-Secret": "secret"})[0], 404)
        self.assertFalse((store.folder(self.brain) / store.FILE).exists())

    def testNotOnTheLocalPage(self):
        self.assertNotIn("devices", Web(Store(self.brain), "1").panels())

    def testSwitchedOnAndOffLeavesNothing(self):
        settings.put(self.brain, "features", {"panel": False})
        kept = settings.path(self.brain) if hasattr(settings, "path") else self.brain / "settings.json"
        before = kept.read_bytes() if kept.exists() else None
        self.assertEqual(features.run(self.brain, "on", "notify"), 0)
        self.assertEqual(features.on(self.brain), ["notify"])
        self.assertEqual(features.run(self.brain, "off", "notify"), 0)
        self.assertEqual((features.on(self.brain), kept.read_bytes() if kept.exists() else None), ([], before))
        self.assertEqual(list((Path(DATA.name) / "brain" / "features").glob("*")), [])

    def testFolderDeleted(self):
        """The parts can be deleted: the commands, the hooks and the page go on without them."""
        copy = Path(self.tmp.name) / "runtime"
        shutil.copytree(RUNTIME, copy, ignore=shutil.ignore_patterns("__pycache__", "static"))
        for part in ("notify", "devices"):
            shutil.rmtree(copy / part)
        settings.put(self.brain, "features", {"notify": True, "panel": False})
        code = ("import sys; sys.path.insert(0, r'%s')\nfrom pathlib import Path\nfrom core import features\nfrom clients import agents, link\nfrom web.app import Web\n"
                "b = Path(r'%s')\nprint(features.on(b), features.panels(b), features.call(b, 'notify', 'tell'), sorted(agents.claudeHooks(more=features.hooks(b, 'claude'))))") % (copy, self.brain)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertIn("[] {} None", out.stdout, out.stderr)
        self.assertNotIn("Notification", out.stdout)
        for args in (["--help"], ["feature", "list", "--brain", str(ROOT)]):
            r = subprocess.run([sys.executable, str(copy / "brain.py"), *args], capture_output=True, text=True, encoding="utf-8")
            self.assertNotIn("Traceback", r.stderr)
            self.assertNotIn("notify after", re.sub(r"(?s)^.*?usage:", "", r.stdout))


class TestLinkDoor(Base):
    def testOnlyTheServiceToken(self):
        """The token of a computer opens /api/link/ and nothing else; a browser never gets in there."""
        pc = {"Origin": None, "X-User": None, "X-Brain-CSRF": None, "CF-Access-Client-Secret": "secret"}
        self.assertEqual(self.ask("POST", "/api/link/hello", {"machine": "ab" * 8, "name": "desk"}, pc)[0], 200)
        for path in ("/api/status", "/api/notes", "/", "/api/devices"):
            self.assertEqual(self.ask("GET", path, None, pc)[0], 401, path)
        self.assertEqual(self.ask("POST", "/api/notes/create", {"text": "x"}, pc)[0], 401)
        self.assertEqual(self.ask("POST", "/api/link/hello", {"machine": "ab" * 8})[0], 401)  # the user's own browser
        self.assertEqual(self.ask("POST", "/api/link/hello", {"machine": "ab" * 8}, {**pc, "Origin": f"https://{HOST}"})[0], 401)
        self.assertEqual(self.ask("GET", "/api/link/hello", None, pc)[0], 404)
        self.assertEqual(self.ask("POST", "/api/link/other", {}, pc)[0], 404)
        for bad in ({}, {"machine": "../../x"}, {"machine": 5}):
            self.assertEqual(self.ask("POST", "/api/link/hello", bad, pc)[0], 400)

    def testAccessService(self):
        a = access.Access("team", "aud1", ["me@example.com"], HOST, fetch=lambda _: {}, services=["pc.access", " "])
        for claims, want in (({"common_name": "pc.access", "sub": ""}, "pc.access"), ({"common_name": "other.access"}, None),
                             ({"common_name": "pc.access", "email": "me@example.com"}, None), ({"email": "me@example.com"}, None), (None, None)):
            with mock.patch.object(a, "claims", lambda _t, c=claims: c):
                self.assertEqual(a.service({"cf-access-jwt-assertion": "t"}), want)
                self.assertIsNone(a.service({"cookie": "CF_Authorization=t"}))
        with mock.patch.object(a, "claims", lambda _t: {"common_name": "pc.access", "sub": ""}):
            self.assertIsNone(a.identity({"cf-access-jwt-assertion": "t"}, {}))  # and it is no user


class TestDevices(Base):
    def testKnownByItsKey(self):
        key, ident = self.hello()
        self.assertEqual(self.hello(key)[1], ident)
        self.assertEqual(self.notices(), [])  # the first device of all is no news
        self.hello(name="Safari · iPhone")
        self.assertEqual(self.notices(), [("device", "Safari · iPhone")])
        self.assertEqual([(x["what"], x["country"], x["ip"]) for x in store.logged(self.brain)], [("newDevice", "TR", "9.9.9.9")] * 2)
        csrf = self.web.csrfFor("me@example.com")
        old = p256.b64(p256.sign(key, b"brain-hello|the token of another session|tr|x"))
        for bad in ({"sig": p256.b64(b"1" * 64)}, {"sig": old}, {"name": "another"}, {"pub": "AAAA"}, {"pub": 5}):
            body = {"pub": p256.publicOf(key), "lang": "tr", "sig": p256.b64(p256.sign(key, f"brain-hello|{csrf}|tr|x".encode())), "name": "x", **bad}
            self.assertEqual(self.ask("POST", "/api/devices/hello", body)[0], 400, bad)

    def testApproval(self):
        """The whole way: the computer shows a code, wrong ones lock it, the right one approves, the page takes it back."""
        self.serve()
        key, ident = self.hello()
        pub = p256.publicOf(key)
        self.assertEqual(self.ask("POST", "/api/devices/approve", {"machine": "ab" * 8, "device": ident, "proof": "0" * 64, "nonce": "0" * 32})[0], 400)  # not known yet
        connect.hello(self.brain, self.conn)
        self.assertEqual(self.ask("POST", "/api/devices/approve", {"machine": "ab" * 8, "device": ident, "proof": "0" * 64, "nonce": "0" * 32})[1], {"error": "noCodeThere"})
        said, result = [], []
        with mock.patch.object(codes, "newCode", lambda: "ABCDEFGH"), mock.patch("builtins.print", lambda *a, **k: said.append(" ".join(map(str, a)))):
            def terminal():
                result.append(codes.add(self.brain))

            def typed(code):
                for _ in range(100):
                    status, out = self.ask("POST", "/api/devices/approve", {"machine": "ab" * 8, "device": ident, "nonce": "ab" * 16,
                                                                                    "proof": codes.proof(code, "ab" * 8, pub, "ab" * 16)})
                    if status == 200:
                        break
                    time.sleep(0.05)
                for _ in range(100):
                    state = self.ask("GET", f"/api/devices?attempt={out['attempt']}")[1]["state"]
                    if state != "asked":
                        return state
                    time.sleep(0.05)
            t = threading.Thread(target=terminal); t.start()
            self.assertEqual([typed("AAAAAAAA"), typed("ABCDEFGH")], ["wrong", "ok"])
            t.join(20)
            self.assertEqual(result, [0])
            self.assertEqual(list(codes.approved(self.brain)), [ident])
            shown = self.ask("GET", "/api/devices")[1]
            self.assertEqual((shown["devices"][0]["approved"], shown["machines"][0]["asks"]), (["ab" * 8], False))
            self.assertEqual(self.notices(), [("machine", "desk"), ("code", "Chrome · Android"), ("approved", "Chrome · Android")])
            self.assertEqual(self.ask("POST", "/api/devices/remove", {"id": ident})[0], 200)
            connect.hello(self.brain, connect.read(self.brain))
            self.assertEqual(codes.approved(self.brain), {})
            connect.hello(self.brain, connect.read(self.brain))
            self.assertEqual(store.read(self.brain)["machines"]["ab" * 8]["revoked"], [])
            _, ident = self.hello(key)  # the same browser again: a device like any new one, not approved
            t = threading.Thread(target=terminal); t.start()
            self.assertEqual([typed("AAAAAAAA") for _ in range(5)], ["wrong"] * 4 + ["locked"])
            t.join(20)
            self.assertEqual((result[1], codes.add(self.brain)), (1, 1))
        self.assertIn("locked", said[-1])
        self.assertNotIn("ABCDEFGH", json.dumps(store.read(self.brain)) + json.dumps(store.logged(self.brain)))

    def testARemovedDeviceIsApprovedNowhere(self):
        """Taken away on the page, its approval ends at whatever the computer sends next; also when the computer was removed too, or the server lost its data."""
        self.serve()
        _, ident = self.hello()
        yes = {ident: {"pub": "x", "name": "x", "since": 1, "used": time.time()}}
        connect.write(self.brain, {**self.conn, "approved": yes})
        connect.hello(self.brain, self.conn)
        self.ask("POST", "/api/devices/remove", {"id": ident})
        self.assertEqual(connect.told(self.brain, connect.ask(self.conn, "event", {"id": "1" * 8, "kind": "done"}))["revoked"], [ident])
        self.assertEqual(codes.approved(self.brain), {})
        for what in ("removeMachine", "lost"):
            _, ident = self.hello()
            connect.write(self.brain, {**self.conn, "approved": {ident: yes[next(iter(yes))]}})
            connect.hello(self.brain, self.conn)
            self.assertEqual(list(codes.approved(self.brain)), [ident])
            self.ask("POST", "/api/devices/remove", {"id": ident})
            if what == "lost":
                (store.folder(self.brain) / store.FILE).unlink()
            else:
                self.ask("POST", "/api/devices/removeMachine", {"id": "ab" * 8})
            connect.hello(self.brain, self.conn)
            self.assertEqual(codes.approved(self.brain), {}, what)

    def testTwoTerminals(self):
        """`brain device add` opened again: the new one counts, the old one ends."""
        self.serve()
        said = []
        with mock.patch("devices.link.WAIT", 0.1), mock.patch("builtins.print", lambda *a, **k: said.append(a[0])):
            t = threading.Thread(target=lambda: said.append(codes.add(self.brain))); t.start()
            for _ in range(100):
                if panel.RUNS.get("ab" * 8) and any("Code:" in str(x) for x in said):
                    break
                time.sleep(0.05)
            connect.ask(self.conn, "codes", {"run": "second", "new": True})
            t.join(10)
            self.assertIn("started again", said[-2])
            self.assertEqual(said[-1], 1)
            self.assertEqual(connect.ask(self.conn, "codes", {"run": "second"})["attempts"], [])

    def testTwoTerminalsAtOnce(self):
        """The first one is still waiting when the second one opens: it hears that at once and judges nothing that was typed for the second."""
        self.serve()
        key, ident = self.hello()
        out, body = [], {"machine": "ab" * 8, "device": ident, "proof": "0" * 64, "nonce": "0" * 32}

        def first():
            try:
                out.append(connect.ask(self.conn, "codes", {"run": "one", "new": True}))
            except connect.LinkError as e:
                out.append(e.code)
        t = threading.Thread(target=first); t.start()
        while panel.RUNS.get("ab" * 8) != "one":
            time.sleep(0.02)
        with mock.patch("devices.link.WAIT", 0):
            connect.ask(self.conn, "codes", {"run": "two", "new": True})
            t.join(5)
            self.assertEqual(out, ["replaced"])
            attempt = self.ask("POST", "/api/devices/approve", body)[1]["attempt"]
            self.assertEqual([a["attempt"] for a in connect.ask(self.conn, "codes", {"run": "two"})["attempts"]], [attempt])

    def testAFileThatCannotBeReadIsNotEmpty(self):
        _, ident = self.hello()
        with mock.patch.object(fsUtil, "currentBytes", side_effect=PermissionError):
            for run in (store.read, lambda b: store.edit(b).__enter__()):
                with self.assertRaises(PanelError) as e:
                    run(self.brain)
                self.assertEqual(e.exception.status, 503)
        self.assertEqual(self.hello()[0] is None, False)  # the lock is free again
        self.assertIn(ident, store.read(self.brain)["devices"])
        path = store.folder(self.brain) / store.FILE
        path.write_text('{"devices": {', encoding="utf-8")
        self.assertEqual(store.read(self.brain)["devices"], {})
        self.assertEqual(path.with_name(store.FILE + ".damaged").read_text("utf-8"), '{"devices": {')

    def testTheComputerRemovedAfterTheDevice(self):
        """The device opens the page again before the computer calls: it needs a new code all the same."""
        self.serve()
        key, ident = self.hello()
        connect.write(self.brain, {**self.conn, "approved": {ident: {"pub": "x", "name": "x", "since": 1, "used": time.time()}}})
        connect.hello(self.brain, self.conn)
        self.ask("POST", "/api/devices/remove", {"id": ident})
        self.ask("POST", "/api/devices/removeMachine", {"id": "ab" * 8})
        self.hello(key)
        connect.hello(self.brain, self.conn)
        self.assertEqual(codes.approved(self.brain), {})
        codes.save(self.brain, lambda c: c["approved"].update({ident: {"since": int(time.time()), "used": time.time()}}))
        connect.told(self.brain, {"revoked": [ident], "asked": int(time.time()) - 5})  # an answer from before this approval
        self.assertEqual(list(codes.approved(self.brain)), [ident])

    def testWhyNotConnected(self):
        """Cloudflare's refusal and the one of the user's own server are told apart; two swapped values are seen before anything is asked."""
        import io  # noqa: PLC0415
        import urllib.error  # noqa: PLC0415
        conn = {"url": "https://brain.example.com", "id": "a.access", "secret": "s", "machine": "ab" * 8, "name": "x"}
        for status, body, word in ((302, b"", "Cloudflare did not let"), (403, b"<html>", "Cloudflare did not let"), (401, b'{"error": "Service token is not valid"}', "Cloudflare did not let"),
                                   (401, b'{"error": "noAccess"}', "your server did not"), (404, b'{"error": "notFound"}', "takes no computers"), (502, b"", "no answer")):
            with mock.patch("urllib.request.OpenerDirector.open", side_effect=urllib.error.HTTPError("u", status, "x", {}, io.BytesIO(body))), self.assertRaises(connect.LinkError) as e:
                connect.ask(conn, "hello")
            self.assertIn(word, connect.why(e.exception, conn))
        with mock.patch("builtins.input", lambda _: "cfast_x"), mock.patch("getpass.getpass", lambda _: "ab.access"), mock.patch.object(connect, "ask", side_effect=AssertionError):
            self.assertEqual(connect.run(self.brain, "https://brain.example.com", None), 1)
        self.assertEqual([access.Access("t", "a", ["m@e"], HOST, services=s).odd for s in ([], ["a.access", ""], ["cfast_x", "b.access"])], [0, 0, 1])

    def testConnected(self):
        """What is written, and only once the server let the computer in; the key of the computer stays with a new address."""
        typed = mock.patch.multiple("builtins", input=lambda _: "CF-Access-Client-Id: a.access"), mock.patch("getpass.getpass", lambda _: " s3 ")
        connect.write(self.brain, {})
        with typed[0], typed[1]:
            with mock.patch.object(connect, "ask", side_effect=connect.LinkError("offline")):
                self.assertEqual((connect.run(self.brain, "https://brain.example.com", None), connect.read(self.brain)), (1, None))
            machine = ""
            for address, url in (("brain.example.com/x", "https://brain.example.com"), ("http://127.0.0.1:7", "http://127.0.0.1:7"), ("http://localhost:7", "http://localhost:7")):
                with mock.patch.object(connect, "ask", return_value={}) as ask:
                    self.assertEqual((connect.run(self.brain, address, "desk"), ask.call_count), (0, 1))
                conn = connect.read(self.brain)
                self.assertEqual((conn["url"], conn["id"], conn["secret"], conn["name"]), (url, "a.access", "s3", "desk"))
                self.assertIn(machine, ("", conn["machine"]))
                machine = conn["machine"]

    def testBadToken(self):
        ask = mock.patch.object(connect, "ask", side_effect=AssertionError("asked"))  # refused before anything is sent
        ask.start()
        self.addCleanup(ask.stop)
        for typed in (["a b", "s"], ["", ""], ["id", "gizliş"]):
            with mock.patch("builtins.input", lambda _: typed[0]), mock.patch("getpass.getpass", lambda _: typed[1]):
                self.assertEqual(connect.run(self.brain, "https://brain.example.com", None), 1)
        for address in ("https://[bad", "https://host:abc", "http://brain.example.com", "https://"):
            self.assertEqual(connect.run(self.brain, address, None), 1)

    def testOneVerdictForOneTry(self):
        self.serve()
        _, ident = self.hello()
        with mock.patch("devices.link.WAIT", 0):
            connect.ask(self.conn, "codes", {"run": "one"})
            body = {"machine": "ab" * 8, "device": ident, "proof": "0" * 64, "nonce": "0" * 32}
            first = self.ask("POST", "/api/devices/approve", body)[1]["attempt"]
            self.assertEqual([a["attempt"] for a in connect.ask(self.conn, "codes", {"run": "one"})["attempts"]], [first])
            self.assertEqual(connect.ask(self.conn, "codes", {"run": "two", "new": True})["attempts"], [])  # typed for the terminal before this one
            second = self.ask("POST", "/api/devices/approve", body)[1]["attempt"]
            connect.ask(self.conn, "verdict", {"attempt": second, "state": "locked", "until": 9e99})
            connect.ask(self.conn, "verdict", {"attempt": second, "state": "locked"})  # sent again
            for attempt, state in ((second, "ok"), (first, "ok")):
                with self.assertRaises(connect.LinkError) as e:
                    connect.ask(self.conn, "verdict", {"attempt": attempt, "state": state})
                self.assertEqual(e.exception.code, "gone")
            self.assertEqual(sum(x["what"] == "locked" for x in store.logged(self.brain)), 1)
            until = self.ask("GET", "/api/devices")[1]["machines"][0]["lockedUntil"]
            self.assertLess(until, time.time() + 4000)
            with self.assertRaises(connect.LinkError):
                connect.ask(self.conn, "hello", {"x": float("nan")})
            codes_ = []
            for n in range(40):
                try:
                    connect.ask(self.conn, "event", {"id": f"{n:08d}", "kind": "done"})
                except connect.LinkError as e:
                    codes_.append(e.code)
        self.assertTrue(codes_ and set(codes_) == {"offline"}, codes_)  # too many at once: the sender tries later

    def testApprovalEndsUnused(self):
        connect.write(self.brain, {"url": "u", "id": "i", "secret": "s", "machine": "m", "approved": {"a": {"used": 1000}, "b": {"used": 1000 + codes.UNUSED}}})
        self.assertEqual(list(codes.approved(self.brain, 1000 + codes.UNUSED + 5)), ["b"])

    def testAnotherTokenCannotSpeakForAComputer(self):
        self.serve()
        connect.hello(self.brain, self.conn)
        with mock.patch.object(FakeAccess, "service", lambda *_: "other.access"), self.assertRaises(connect.LinkError) as e:
            connect.hello(self.brain, self.conn)
        self.assertEqual(e.exception.code, "otherService")

    def testLogKeepsNinetyDays(self):
        store.log(self.brain, "old", "a")
        store.log(self.brain, "new", "b")
        path = store.folder(self.brain) / store.LOG
        path.write_text(path.read_text("utf-8").replace(re.search(r'"at": \d+', path.read_text("utf-8"))[0], '"at": 5', 1) + "broken\n", encoding="utf-8")
        self.assertEqual([x["what"] for x in store.logged(self.brain)], ["new"])
        self.assertEqual(len(path.read_text("utf-8").splitlines()), 1)


class TestPush(Base):
    URL = "https://fcm.googleapis.com/fcm/send/abc"

    def wait(self, count):
        for _ in range(100):
            if len(self.posts) >= count:
                return
            time.sleep(0.02)
        self.fail(f"{self.posts}")

    def testOnlyToPushServices(self):
        """The address comes from a request: the server calls nothing but the browsers' push services."""
        self.assertTrue(all(push.isService(u) for u in (self.URL, "https://web.push.apple.com/x", "https://wns2-by3p.notify.windows.com/w/?token=a%2f",
                                                        "https://updates.push.services.mozilla.com/wpush/v2/x")))
        for bad in ("http://fcm.googleapis.com/x", "https://127.0.0.1/", "https://fcm.googleapis.com.evil.com/", "https://a@fcm.googleapis.com/", "https://evilpush.apple.com/",
                    "https://fcm.googleapis.com:8443/", "https://fcm.googleapis.com/a b", "https://fcm.googleapis.com/\r\nX: y", "https://a%20.push.apple.com/x", "", None, 5):
            self.assertFalse(push.isService(bad), bad)
        _, ident = self.hello()
        self.assertEqual(self.ask("POST", "/api/notify/on", {"device": ident, "endpoint": "https://127.0.0.1/"})[0], 400)

    def testTextIsFetchedByTheDevice(self):
        _, a = self.hello()
        _, b = self.hello()
        for ident in (a, b):
            self.assertEqual(self.ask("POST", "/api/notify/on", {"device": ident, "endpoint": f"{self.URL}{ident}"})[0], 200)
        seq = self.ask("GET", f"/api/notify?device={a}")[1]["seq"]
        push.tell(self.brain, "done", "Claude · app", "all green", machine="desk", op="one", skip=b)
        push.tell(self.brain, "done", "Claude · app", "all green", machine="desk", op="one")  # sent twice, told once
        self.wait(1)
        self.assertEqual(self.posts, [self.URL + a])
        out = self.ask("GET", f"/api/notify?device={a}&after={seq}")[1]
        self.assertEqual([(n["title"], n["text"], n["machine"]) for n in out["items"]], [("Claude · app", "all green", "desk")])
        self.assertEqual(self.ask("GET", f"/api/notify?device={b}&after={seq}")[1]["items"], [])
        self.ask("POST", "/api/notify/detail", {"device": a, "on": False})
        self.assertEqual([sorted(n) for n in self.ask("GET", f"/api/notify?device={a}&after={seq}")[1]["items"]], [["at", "kind", "seq"]])
        self.assertEqual(self.ask("GET", "/api/notify?device=nobody")[0], 404)

    def testGivenUpByTheBrowser(self):
        _, ident = self.hello()
        self.ask("POST", "/api/notify/on", {"device": ident, "endpoint": self.URL})
        self.status = 410
        push.wakeAll(self.brain, [(ident, self.URL)])
        self.assertNotIn("push", store.read(self.brain)["devices"][ident])

    def testTriedAgain(self):
        self.status, waits = 0, []
        push.wakeAll(self.brain, [("x", self.URL)], waits.append)
        self.assertEqual((len(self.posts), waits), (4, list(push.RETRY)))

    def testSignedForTheService(self):
        key = push.key(self.brain)
        head, _, k = push.authorization(key, self.URL, 1000).partition(", k=")
        a, b, sig = head.removeprefix("vapid t=").split(".")
        self.assertTrue(p256.verify(k, f"{a}.{b}".encode(), sig))
        self.assertEqual({x: json.loads(p256.unb64(b))[x] for x in ("aud", "exp")}, {"aud": "https://fcm.googleapis.com", "exp": 1000 + 43200})
        self.assertEqual(self.ask("GET", "/api/notify")[1], {"key": k})


class TestWhatIsWorthIt(Base):
    """On the computer: a turn longer than the minutes, a question; not when the user sits there."""

    def setUp(self):
        super().setUp()
        self.serve()
        self.data = {"session_id": "s1", "cwd": "C:/code/app", "last_assistant_message": "**Done**: `x` works.\n```\ncode\n```"}
        patch = mock.patch.object(presence, "idle", lambda *_: self.idle)
        patch.start(); self.addCleanup(patch.stop)
        self.idle = 500.0

    def turn(self, seconds, agent="claude", **more):
        now = time.time()
        with mock.patch.object(hook.time, "time", lambda: now - seconds):
            hook.begin(self.brain, agent, self.data)
        hook.end(self.brain, agent, {**self.data, **more})
        return sender.send(self.brain, pause=lambda _: None)

    def testLongTurn(self):
        self.assertEqual((self.turn(60), self.turn(121)), (0, 1))
        n = store.read(self.brain)["notices"][-1]
        self.assertEqual((n["kind"], n["title"], n["text"], n["machine"]), ("done", "Claude · app", "Done: x works.", "desk"))
        self.assertEqual(cli.run(self.brain, "after", "0.5"), 0)
        self.assertEqual(self.turn(60), 1)

    def testUserIsHere(self):
        self.idle = 0.0
        now = [time.time()]

        def pause(seconds):
            now[0] += seconds
            self.idle = 1.0  # types on
        hook.asks(self.brain, "claude", {**self.data, "message": "Claude needs your permission"})
        self.assertEqual(sender.send(self.brain, pause, lambda: now[0]), 0)
        self.assertEqual(sender.waiting(self.brain), [])
        self.idle = 0.0
        hook.asks(self.brain, "claude", {**self.data, "message": "Claude needs your permission"})
        begun = now[0] = time.time()

        def away(seconds):
            now[0] += seconds
            self.idle = now[0] - begun
        self.assertEqual(sender.send(self.brain, away, lambda: now[0]), 1)
        self.assertEqual(self.notices()[-1], ("asks", "Claude · app"))

    def testNoConnection(self):
        """It stays and goes later, once."""
        with mock.patch.object(connect, "ask", side_effect=connect.LinkError("offline")):
            self.assertEqual(self.turn(500), 0)
        self.assertEqual(len(sender.waiting(self.brain)), 1)
        self.assertEqual((sender.send(self.brain), sender.send(self.brain)), (1, 0))
        with mock.patch.object(connect, "ask", side_effect=connect.LinkError("offline")):
            self.turn(500)
        self.assertEqual(sender.send(self.brain, clock=lambda: time.time() + sender.OLD + 60), 0)
        self.assertEqual(sender.waiting(self.brain), [])

    def testANewOneDoesNotWaitForAnOld(self):
        """The connection was gone and is back: what comes now goes now, not after the old one's long pause."""
        self.turn(500)
        with mock.patch.object(sender, "start", lambda *_: None):
            hook.asks(self.brain, "claude", {**self.data, "message": "old"})
        gone, slept = [True], []
        real = connect.ask

        def pause(seconds):
            slept.append(seconds)
            if sum(slept) >= 60 and gone[0]:
                gone[0] = False
                hook.asks(self.brain, "claude", {**self.data, "message": "new"})

        def ask(*a, **k):
            if gone[0]:
                raise connect.LinkError("offline")
            return real(*a, **k)
        with mock.patch.object(connect, "ask", ask):
            self.assertEqual(sender.send(self.brain, pause), 2)
        self.assertEqual((set(slept), sum(slept)), ({5}, 60))

    def testATurnThatGoesOn(self):
        """Another hook let the agent go on after a minute: the notice comes when it is really done, once."""
        now = time.time()
        with mock.patch.object(hook.time, "time", lambda: now - 1800):
            hook.begin(self.brain, "claude", self.data)
        with mock.patch.object(hook.time, "time", lambda: now - 1740):
            hook.end(self.brain, "claude", self.data)
        for _ in range(2):
            hook.end(self.brain, "claude", self.data)
        self.assertEqual(sender.send(self.brain, pause=lambda _: None), 1)

    def testAntigravity(self):
        self.data = {"conversationId": "c1", "workspacePaths": ["C:/code/app"], "fullyIdle": True}
        hook.end(self.brain, "antigravity", self.data)
        hook.end(self.brain, "antigravity", {**self.data, "terminationReason": "USER_CANCELED"})
        self.idle = 30.0
        hook.end(self.brain, "antigravity", self.data)
        self.assertEqual(len(sender.waiting(self.brain)), 1)

    def testNotConnectedWritesNothing(self):
        connect.file(self.brain).unlink()
        self.assertEqual(self.turn(500), 0)
        self.assertFalse(sender.home(self.brain).exists())

    def testHookScripts(self):
        """As an agent runs them: silent, exit 0, also with rubbish."""
        for raw in (json.dumps(self.data), "rubbish", ""):
            r = subprocess.run([sys.executable, "-I", str(RUNTIME / "hooks" / "asks.py"), "--agent", "codex"], input=raw, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)


class TestP256(unittest.TestCase):
    def testRfc6979(self):
        key = p256.b64(bytes.fromhex("C9AFA9D845BA75166B5C215767B1D6934E50C3DB36E89B127B8A622B120F6721"))
        self.assertEqual(p256.sign(key, b"sample").hex().upper(), "EFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716"
                                                                  "F7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8")
        pub = p256.publicOf(key)
        self.assertTrue(p256.verify(pub, b"sample", p256.sign(key, b"sample")))
        self.assertFalse(p256.verify(pub, b"samplf", p256.sign(key, b"sample")))
        self.assertFalse(p256.verify(pub, b"sample", b"\0" * 64))


if __name__ == "__main__":
    unittest.main()
