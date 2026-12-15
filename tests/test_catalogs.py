"""Model-list retries and private per-account fallback, without live traffic."""

import json
import os
import ssl
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from relayproof.catalogs import AccessDenied, cache_catalog, cached_catalog, catalog
from relayproof.workflow import Halt


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        env = patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "fixture-private",
                "STA1N_API_KEY": "fixture-private",
                "XDG_STATE_HOME": tmp.name,
                "LOCALAPPDATA": tmp.name,
            },
        )
        env.start()
        self.addCleanup(env.stop)

    @patch("relayproof.catalogs.time.sleep")
    @patch("relayproof.catalogs.api_opener")
    def test_retry_once_for_network_only(self, opener, sleep):
        response = opener.return_value.open.return_value
        response.__enter__.return_value.read.return_value = json.dumps(
            {"data": [{"id": "model-a"}, {}, {"id": "model-a"}]}
        ).encode()
        opener.return_value.open.side_effect = [urllib.error.URLError(TimeoutError()), response]
        self.assertEqual(catalog("sta1n"), ["model-a"])
        self.assertEqual(opener.return_value.open.call_count, 2)
        req = opener.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url, "https://sta1n.ai/v1/models")
        self.assertEqual(req.get_method(), "GET")
        self.assertTrue(req.get_header("Authorization").startswith("Bearer "))
        sleep.assert_called_once()

    @patch("relayproof.catalogs.api_opener")
    def test_no_retry_for_credentials_rate_limits_or_certificate(self, opener):
        for code in (401, 403, 429):
            opener.reset_mock()
            opener.return_value.open.side_effect = urllib.error.HTTPError("", code, "fixture-private", {}, None)
            with self.assertRaises(AccessDenied if code != 429 else Halt) as raised:
                catalog("openai")
            self.assertIn(str(code), str(raised.exception))
            self.assertNotIn("fixture-private", str(raised.exception))
            self.assertEqual(opener.return_value.open.call_count, 1)
        opener.reset_mock()
        opener.return_value.open.side_effect = urllib.error.URLError(ssl.SSLCertVerificationError())
        with self.assertRaisesRegex(Halt, "证书"):
            catalog("openai")
        self.assertEqual(opener.return_value.open.call_count, 1)

    def test_private_cache_account_and_expiration(self):
        cache_catalog("openai", ["first", "second"])
        self.assertEqual(cached_catalog("openai"), ["first", "second"])
        (path,) = self.folder.rglob("models-openai.json")
        self.assertNotIn("fixture-private", path.read_text())
        if os.name != "nt":
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        with patch.dict(os.environ, {"OPENAI_API_KEY": "other-account"}):
            self.assertEqual(cached_catalog("openai"), [])
        os.utime(path, (1, 1))
        self.assertEqual(cached_catalog("openai"), [])
        cache_catalog("openai", [])
        self.assertFalse(path.exists())

    @patch("relayproof.catalogs.time.sleep")
    @patch("relayproof.catalogs.desktop_proxy", return_value="http://127.0.0.1:8889")
    @patch("relayproof.catalogs.api_opener")
    def test_proxy_retry_after_reset_or_truncated_transfer(self, opener, proxy, sleep):
        from unittest.mock import MagicMock, call

        full = MagicMock()
        full.__enter__.return_value.read.return_value = b'{"data":[{"id":"ok"}]}'
        full.__enter__.return_value.length = 0
        partial = MagicMock()
        partial.__enter__.return_value.read.return_value = b'{"data":['
        partial.__enter__.return_value.length = 32
        for failure in (partial, urllib.error.URLError(ConnectionResetError())):
            opener.reset_mock()
            proxy.reset_mock()
            opener.return_value.open.side_effect = [failure, full]
            self.assertEqual(catalog("openai"), ["ok"])
            proxy.assert_called_once_with("https://api.openai.com/v1/models")
            self.assertEqual(opener.call_args_list, [call(proxy=None), call(proxy=proxy.return_value)])
            a, b = opener.return_value.open.call_args_list
            self.assertIsNot(a.args[0], b.args[0])
            self.assertEqual(a.args[0].full_url, b.args[0].full_url)
            self.assertEqual(b.args[0].get_method(), "GET")

    @patch("relayproof.catalogs.time.sleep")
    @patch("relayproof.catalogs.desktop_proxy", return_value="http://127.0.0.1:8889")
    @patch("relayproof.catalogs.api_opener")
    def test_no_stale_cache_on_proxy_rejection(self, opener, proxy, sleep):
        opener.return_value.open.side_effect = [
            ConnectionResetError(), urllib.error.HTTPError("", 401, "fixture-private", {}, None)
        ]
        with self.assertRaisesRegex(AccessDenied, "401"):
            catalog("openai")
        self.assertEqual(opener.return_value.open.call_count, 2)

    @patch("relayproof.desktop_proxy.sys.platform", "linux")
    @patch("relayproof.desktop_proxy.urllib.request.getproxies", return_value={})
    @patch("relayproof.desktop_proxy._setting")
    def test_only_eligible_local_proxy(self, read, env):
        from relayproof.desktop_proxy import desktop_proxy

        url = "https://api.openai.com/v1/models"
        read.side_effect = ["manual", ["localhost"], "127.0.0.1", 8889]
        self.assertEqual(desktop_proxy(url), "http://127.0.0.1:8889")
        for settings in (["none"], ["manual", ["*.openai.com"]], ["manual", [], "remote.example"],
                         ["manual", [], "localhost", 99999], [FileNotFoundError()]):
            read.side_effect = settings
            self.assertIsNone(desktop_proxy(url))
        read.reset_mock()
        for env.return_value in ({"https":"http://other"}, {"no":"openai.com"}, {"no":"*"}):
            self.assertIsNone(desktop_proxy(url))
        read.assert_not_called()
