"""Installable app: manifest, service worker and icons are served."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "app"))
_BASE = tempfile.mkdtemp(prefix="sbinst-")
os.environ.setdefault("DATA_DIR", os.path.join(_BASE, "data"))
os.environ.setdefault("BOARD_DIR", os.path.join(_BASE, "board"))
os.environ.setdefault("LIBRARY_DIR", os.path.join(_BASE, "library"))

import server  # noqa: E402


def tearDownModule():
    shutil.rmtree(_BASE, True)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.client = server.app.test_client()

    def test_manifest(self):
        r = self.client.get("/manifest.webmanifest")
        self.assertEqual(r.status_code, 200)
        self.assertIn("manifest+json", r.content_type)
        m = json.loads(r.data)
        self.assertEqual(m["start_url"], "/")
        self.assertEqual(m["display"], "standalone")
        sizes = {i["sizes"] for i in m["icons"]}
        self.assertTrue({"192x192", "512x512"} <= sizes)
        self.assertTrue(any(i.get("purpose") == "maskable" for i in m["icons"]))
        for i in m["icons"]:
            ir = self.client.get(i["src"])
            self.assertEqual(ir.status_code, 200, i["src"])
            self.assertTrue(ir.data.startswith(b"\x89PNG"))
            ir.close()

    def test_service_worker_at_root_not_cached(self):
        r = self.client.get("/sw.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r.content_type)
        self.assertIn("no-cache", r.headers.get("Cache-Control", ""))
        body = r.data.decode()
        self.assertIn("fetch", body)
        self.assertIn("/api/", body)  # api calls are never served from the cache

    def test_page_links_manifest_and_registers_worker(self):
        html = self.client.get("/").data.decode()
        self.assertIn('rel="manifest"', html)
        self.assertIn("apple-touch-icon", html)
        self.assertIn('name="theme-color"', html)
        self.assertIn("serviceWorker", self.client.get("/static/app.js").data.decode())


if __name__ == "__main__":
    unittest.main()
