import unittest

from wx_cli_exporter import WxCliError, normalize_history


class NormalizeHistoryTests(unittest.TestCase):
    def test_converts_current_wx_cli_wrapper(self):
        result = normalize_history({
            "chat": "测试群",
            "username": "123@chatroom",
            "chat_type": "group",
            "messages": [
                {"local_id": 8, "timestamp": 20, "sender": "甲", "type": "image", "content": "[图片]"},
                {"local_id": 7, "timestamp": 10, "sender": "乙", "type": "text", "content": "你好"},
            ],
            "meta": {"status": "ok"},
        }, "测试群")

        self.assertTrue(result["is_group"])
        self.assertEqual([m["local_id"] for m in result["messages"]], [7, 8])
        self.assertNotIn("type", result["messages"][0])
        self.assertEqual(result["source_meta"]["status"], "ok")

    def test_accepts_data_results_compatibility_shape(self):
        result = normalize_history({"data": {
            "chat": "张三",
            "results": [{"create_time": 10, "sender_display": "张三", "msg_type": "text", "content": "ok"}],
        }}, "张三")
        self.assertEqual(result["messages"][0]["sender"], "张三")
        self.assertEqual(result["messages"][0]["local_id"], 1)

    def test_rejects_non_list_messages(self):
        with self.assertRaises(WxCliError):
            normalize_history({"messages": {}}, "bad")


if __name__ == "__main__":
    unittest.main()
