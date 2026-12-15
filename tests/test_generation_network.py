"""A connection handshake may be repeated, a generation POST must never be replayed."""

import http.client
import io
import os
import ssl
import unittest
import urllib.error
from unittest.mock import patch

from relayproof.exchange import chat
from relayproof.workflow import Halt


@patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-private"})
class GenerationNetworkTests(unittest.TestCase):
    @patch("relayproof.exchange.desktop_proxy", return_value="http://127.0.0.1:8889")
    @patch("relayproof.exchange.api_opener")
    def test_selected_proxy_and_stream(self, build, proxy):
        resp = build.return_value.open.return_value.__enter__.return_value
        resp.headers.get_content_type.return_value = "text/event-stream"
        resp.readline.side_effect = io.BytesIO(
            b'data: {"type":"response.completed","response":{"status":"completed","output":'
            b'[{"type":"message","content":[{"type":"output_text","text":"OK"}]}]}}\n\n'
        ).readline
        self.assertEqual(chat("openai", "m", "test", "high", lambda x: None)[0], "OK")
        build.assert_called_once_with(proxy=proxy.return_value, generation=True)
        self.assertEqual(build.return_value.open.call_args.args[0].get_method(), "POST")

    @patch("relayproof.exchange.desktop_proxy", return_value=None)
    @patch("relayproof.exchange.time.sleep")
    @patch("http.client.HTTPSConnection.connect")
    def test_handshake_failure_only(self, connect, sleep, proxy):
        connect.side_effect = ConnectionResetError("fixture-private")
        with self.assertRaisesRegex(Halt, "连接被重置") as error:
            chat("openai", "m", "test")
        self.assertNotIn("fixture-private", str(error.exception))
        self.assertEqual(connect.call_count, 2)
        sleep.assert_called_once()
        connect.reset_mock()
        connect.side_effect = ssl.SSLCertVerificationError()
        with self.assertRaisesRegex(Halt, "证书验证失败"):
            chat("openai", "m", "test")
        self.assertEqual(connect.call_count, 1)

    @patch("relayproof.exchange.desktop_proxy", return_value=None)
    @patch("relayproof.exchange.api_opener")
    def test_after_send_and_stream_failures_never_replayed(self, build, proxy):
        for exc, hint in ((ConnectionResetError(), "重置"), (TimeoutError(), "超时"),
                          (http.client.IncompleteRead(b"fixture-private"), "接收不完整"),
                          (urllib.error.HTTPError("", 429, "fixture-private", {}, None), "429")):
            build.reset_mock()
            build.return_value.open.side_effect = exc
            with self.assertRaisesRegex(Halt, hint) as error:
                chat("openai", "m", "test")
            self.assertNotIn("fixture-private", str(error.exception))
            self.assertEqual(build.return_value.open.call_count, 1)
        build.reset_mock()
        build.return_value.open.side_effect = None
        resp = build.return_value.open.return_value.__enter__.return_value
        resp.read.return_value = b"<html>fixture-private</html>"
        with self.assertRaisesRegex(Halt, "JSON") as error:
            chat("openai", "m", "test")
        self.assertNotIn("fixture-private", str(error.exception))
        self.assertEqual(build.return_value.open.call_count, 1)
