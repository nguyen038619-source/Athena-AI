import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
from training_lab import cli
from teacher_model import download

BODY = bytes(range(256))*9000
SHA = hashlib.sha256(BODY).hexdigest()


class Server(BaseHTTPRequestHandler):
    """A stand-in for the model host. "mode" picks how it misbehaves."""
    mode, ranges = "good", []

    def do_GET(self):
        wanted = self.headers.get("Range"); type(self).ranges.append(wanted)
        if self.mode == "gone": return self.send_error(404)
        start = int(wanted[6:-1]) if wanted and self.mode != "no-resume" else 0
        body = (bytes(len(BODY)) if self.mode == "damaged" else BODY)[start:]
        self.send_response(206 if start else 200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body[:900000] if self.mode in ("drops", "no-resume") and len(self.ranges) == 1 else body)

    def log_message(self, *_): pass


class DownloadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.folder = Path(folder.name)
        Server.mode, Server.ranges = "good", []
        server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.url = f"http://127.0.0.1:{server.server_port}/teacher"

    def get(self, **options): return download.download(self.folder, self.url, len(BODY), SHA, tries=2, pause=0, say=lambda _: None, **options)

    def test_downloads_once_and_leaves_no_partial_file(self):
        path = self.get()
        self.assertEqual(path.read_bytes(), BODY); self.assertEqual([p.name for p in self.folder.iterdir()], [download.NAME])
        self.get(); self.assertEqual(len(Server.ranges), 1)

    def test_resumes_after_a_dropped_connection_and_after_a_restart(self):
        Server.mode = "drops"
        self.assertEqual(self.get().read_bytes(), BODY); self.assertRegex(Server.ranges[1], r"^bytes=[1-9]\d*-$")
        (self.folder/download.NAME).unlink(); (self.folder/(download.NAME+".part")).write_bytes(BODY[:1000]); Server.mode = "good"
        self.assertEqual(self.get().read_bytes(), BODY); self.assertEqual(Server.ranges[-1], "bytes=1000-")

    def test_starts_again_if_the_server_cannot_resume(self):
        Server.mode = "no-resume"
        self.assertEqual(self.get().read_bytes(), BODY)

    def test_a_damaged_file_is_removed_and_never_named_as_the_teacher(self):
        Server.mode = "damaged"
        with self.assertRaisesRegex(ValueError, "damaged"): self.get()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_keeps_a_file_it_does_not_recognise(self):
        (self.folder/download.NAME).write_bytes(b"mine")
        with self.assertRaisesRegex(ValueError, "not the expected"): self.get()
        self.assertEqual((self.folder/download.NAME).read_bytes(), b"mine")

    def test_failures_end_with_the_direct_link(self):
        Server.mode = "gone"
        text, real = io.StringIO(), download.download
        with mock.patch.object(download, "URL", self.url), mock.patch.object(download, "download", lambda folder: real(folder, self.url, len(BODY), SHA, say=lambda _: None)), \
                contextlib.redirect_stderr(text), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["get-teacher", "--to", str(self.folder)]), 1)
        self.assertIn("404", text.getvalue()); self.assertIn("Direct link: "+self.url, text.getvalue())

    def test_no_space_is_reported_before_downloading(self):
        with mock.patch.object(download.shutil, "disk_usage", return_value=mock.Mock(free=1000)), self.assertRaisesRegex(ValueError, "disk space"): self.get()
        self.assertEqual(Server.ranges, [])

    def test_only_the_teacher_is_offered(self):
        self.assertIn("7b", download.NAME); self.assertTrue(download.URL.endswith(download.NAME))
        self.assertNotIn("0.5b", Path(download.__file__).read_text(encoding="utf8").lower())


if __name__ == "__main__": unittest.main()
