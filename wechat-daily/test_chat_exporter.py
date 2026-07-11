import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chat_exporter import (
    ChatExportError,
    _normalize_api_message,
    _resolve_session,
    export_chat,
    export_with_api,
)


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

    def test_api_export_continues_after_backend_page_cap(self):
        session = {"name": "测试群", "username": "room@chatroom", "isGroup": True}
        pages = [
            {"messages": [{"createTime": 1, "content": "一"}], "hasMore": True},
            {"messages": [{"createTime": 2, "content": "二"}], "hasMore": False},
        ]
        with tempfile.TemporaryDirectory() as directory, patch("chat_exporter.ensure_api"), patch(
            "chat_exporter._sessions", return_value=[session]
        ), patch("chat_exporter._request_json", side_effect=pages) as request:
            result = export_with_api("测试群", Path(directory) / "out.json", "http://local", 1000)
        self.assertEqual(len(result["messages"]), 2)
        self.assertEqual(request.call_count, 2)


if __name__ == "__main__":
    unittest.main()
