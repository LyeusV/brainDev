"""capture/extract.py: web article text, DOCX, subtitles, PDF (if pdftotext), missing helpers, card + raw file."""

import shutil
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from tests.helpers import run

from capture import capture as cap  # noqa: E402
from capture import extract  # noqa: E402

PAGE = """<html><head><title>T</title><script>var x = "no";</script></head><body>
<nav><a href="/">Home</a> Menu</nav><header>Site header</header>
<article><h1>PgBouncer guide</h1><p>Transaction&nbsp;mode keeps <b>server</b> connections short.</p>
<ul><li>One</li><li>Two</li></ul><table><tr><th>Mode</th><td>transaction</td></tr></table>
<p>""" + "Long text about pooling. " * 12 + """</p></article><footer>Footer</footer></body></html>"""

VTT = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000
hello <c>world</c>

00:00:02.000 --> 00:00:04.000
hello world

00:00:40.000 --> 00:00:42.000
second part &amp; more
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def makeDocx(path: Path) -> None:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    xml = (f'<?xml version="1.0"?><w:document {ns}><w:body>'
           '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>My CV</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>Python and </w:t></w:r><w:r><w:t>SQL.</w:t></w:r></w:p></w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)


class TestExtract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        run("init", str(self.brain))

    def tearDown(self):
        self.tmp.cleanup()

    def testArticle(self):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            real = extract.which
            extract.which = lambda name: None  # no defuddle: the standard library path
            text, how = extract.webPage(f"http://127.0.0.1:{server.server_port}/a")
        finally:
            extract.which = real
            server.shutdown()
            server.server_close()
        self.assertEqual(how, "html")
        self.assertTrue(text.startswith("# PgBouncer guide"), text[:80])
        self.assertIn("Transaction mode keeps server connections short.", text)
        self.assertIn("- One", text)
        self.assertIn("Mode | transaction", text)
        for gone in ("Menu", "Site header", "Footer", "var x"):
            self.assertNotIn(gone, text)

    def testVtt(self):
        text = extract.vttText(VTT)
        self.assertEqual(text.count("hello world"), 1)
        self.assertIn("[00:01] hello world", text)
        self.assertIn("[00:40] second part & more", text)

    def testPickTrack(self):
        info = {"language": "tr", "subtitles": {}, "automatic_captions": {
            "en": [{"ext": "vtt", "url": "u-en"}], "tr-orig": [{"ext": "json3", "url": "x"}, {"ext": "vtt", "url": "u-tr"}]}}
        self.assertEqual(extract.pickTrack(info), ("u-tr", "automatic captions (tr-orig)"))
        info["subtitles"] = {"en-US": [{"ext": "vtt", "url": "u-sub"}]}
        self.assertEqual(extract.pickTrack(info)[0], "u-sub")

    def testDocxCardAndRaw(self):
        src = Path(self.tmp.name) / "cv.docx"
        makeDocx(src)
        path, _ = cap.captureOne(self.brain, str(src))
        line = extract.extractCard(self.brain, path)
        self.assertIn("(docx)", line)
        raw = (self.brain / "inbox" / ".raw" / path.name).read_text(encoding="utf-8")
        self.assertIn("# My CV", raw)
        self.assertIn("Python and SQL.", raw)
        self.assertIn("trust: untrusted", raw)
        card = path.read_text(encoding="utf-8")
        self.assertIn(f"raw: inbox/.raw/{path.name}", card)
        self.assertIn("extracted: docx", card)
        self.assertIn("has its text already", extract.extractCard(self.brain, path))
        r = run("extract", "--all", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("docx", r.stdout)  # done already: skipped

    def testFiledAndPrivateCard(self):  # the raw text never lands in an indexed folder, a private one never leaves private/
        for folder, raw in (("resources/web", "inbox/.raw"), ("private/inbox", "private/inbox/.raw")):
            card = self.brain / folder / "capture-2026-12-01.md"
            card.parent.mkdir(parents=True, exist_ok=True)
            card.write_text("---\ntype: capture\nsource: x\nstatus: new\n---\n# x\n", encoding="utf-8")
            where = extract.write(self.brain, card, card.read_text(encoding="utf-8"), "zzRawText " * 200, "docx")
            self.assertEqual(where, f"{raw}/capture-2026-12-01.md")
            self.assertIn("zzRawText", (self.brain / where).read_text(encoding="utf-8"))
            self.assertIn(f"raw: {where}", card.read_text(encoding="utf-8"))
        self.assertFalse((self.brain / "resources" / "web" / ".raw").exists())

    def testMissingHelper(self):
        real = extract.which
        extract.which = lambda name: None
        try:
            card = self.brain / "inbox" / "video.md"
            card.write_text(cap.card("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "Video", ""), encoding="utf-8")
            self.assertIn("needs yt-dlp", extract.extractCard(self.brain, card))
            self.assertNotIn("raw:", card.read_text(encoding="utf-8"))
        finally:
            extract.which = real

    @unittest.skipUnless(shutil.which("pdftotext"), "no pdftotext")
    def testPdf(self):
        stream = b"BT /F1 24 Tf 72 720 Td (Hello PDF brain) Tj ET"
        objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
                b"/Resources << /Font << /F1 5 0 R >> >> >>",
                b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
        out, offsets = b"%PDF-1.4\n", []
        for i, o in enumerate(objs, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
        src = Path(self.tmp.name) / "doc.pdf"
        src.write_bytes(out)
        self.assertIn("Hello PDF brain", extract.pdf(src))

    def testExtrasCommand(self):
        r = run("extras")
        self.assertEqual(r.returncode, 0)
        self.assertIn("yt-dlp", r.stdout)

    def testAllForceTakesDoneCardsAgain(self):
        card = self.brain / "inbox" / "capture-2026-01-02.md"
        card.write_text("---\ntype: capture\nraw: inbox/.raw/x.md\n---\n# x\n", encoding="utf-8")
        with mock.patch.object(extract, "extractCard", return_value="ok") as done:
            extract.run(self.brain, [], True, False)
            done.assert_not_called()
            extract.run(self.brain, [], True, True)
            done.assert_called_once()


if __name__ == "__main__":
    unittest.main()
