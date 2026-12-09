"""Offline tests for the local demo server's request guards. No model is called."""
import http.client
import io
import json
import os
import sys
import threading
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app  # noqa: E402


class LocalDemoServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = app.Demo()
        cls.server = app.LocalServer(("127.0.0.1", 0), None)
        cls.port = cls.server.server_address[1]
        cls.server.RequestHandlerClass = app.make_handler(cls.demo, cls.port)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, method, path, body=None, host=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body=body, headers={"Host": host or f"127.0.0.1:{self.port}", **headers})
            response = connection.getresponse()
            return response.status, response.getheader("Content-Security-Policy"), response.read()
        finally:
            connection.close()

    def post(self, payload, **headers):
        headers.setdefault("Content-Type", "application/json")
        return self.call("POST", "/api/decide", json.dumps(payload).encode("utf-8"), **headers)

    def test_page_and_samples(self):
        status, csp, _ = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("default-src 'none'", csp)
        status, _, body = self.call("GET", "/api/meta")
        meta = json.loads(body)
        self.assertEqual((status, len(meta["samples"]), len(meta["questions"])), (200, 52, 6))

    def test_rejects_other_hosts_and_origins(self):
        self.assertEqual(self.call("GET", "/", host="decision-demo.example")[0], 403)
        self.assertEqual(self.post({"narrative": "x"}, Origin="https://attacker.example")[0], 403)

    def test_rejects_bad_requests_before_calling_a_model(self):
        self.assertEqual(self.post({"narrative": "x"}, **{"Content-Type": "text/plain"})[0], 415)
        status, _, body = self.post({"narrative": "   "})
        self.assertEqual((status, json.loads(body)["error"]), (400, "Enter an event narrative."))

    def test_exits_when_no_model_is_configured(self):
        names = ("MSDECISION_ENDPOINT", "MSDECISION_DEPLOYMENT", "OPENJEV_URL", "JEV_API_KEY", "TYPESAFE_API_KEY")
        clean = {k: v for k, v in os.environ.items() if k not in names}
        with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(app, "load_dotenv"), \
                redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(app.main(["--port", "0"]), 2)
        self.assertIn("Copy .env.example to .env", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
