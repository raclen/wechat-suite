import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chat_exporter import ChatExportError, _normalize_api_message, _resolve_session, export_chat


class ApiAdapterTests(unittest.TestCase):
    def test_resolves_exact_name_before_partial(self):
        sessions = [
            {"name": "项目群", "username": "one@chatroom"},
            {"name": "项目群备份", "username": "two@chatroom"},
        ]
        self.assertEqual(_resolve_session(sessions, "项目群")["username"], "one@chatroom")

    def test_rejects_ambiguous_partial_name(self):
        sessions = [
            {"name": "项目一群", "username": "one@chatroom"},
            {"name": "项目二群", "username": "two@chatroom"},
        ]
        with self.assertRaises(ChatExportError):
            _resolve_session(sessions, "项目")

    def test_normalizes_api_message(self):
        message = _normalize_api_message({
            "localId": 12,
            "createTime": 1234,
            "senderDisplayName": "成员",
            "senderUsername": "wxid_member",
            "renderType": "link",
            "content": "标题",
            "url": "https://example.com",
        }, 1)
        self.assertEqual(message["local_id"], 12)
        self.assertEqual(message["type"], "link")
        self.assertEqual(message["sender_username"], "wxid_member")

    def test_auto_uses_legacy_backend_outside_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "chat.json"
            expected = {"chat": "测试群", "messages": []}
            with patch("chat_exporter.sys_platform_windows", return_value=False), patch(
                "chat_exporter.export_with_legacy", return_value=expected
            ) as legacy:
                result = export_chat("测试群", output, backend="auto", decrypt_repo=Path(directory))
            self.assertEqual(result, expected)
            legacy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
