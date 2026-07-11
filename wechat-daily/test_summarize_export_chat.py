import unittest
from datetime import datetime

from summarize_export_chat import build_chat_text, build_prompt, filter_messages


class TimeRangeTests(unittest.TestCase):
    def test_cross_day_messages_keep_dates_in_model_input(self):
        messages = [
            {"timestamp": int(datetime(2026, 7, 10, 23, 30).timestamp()), "sender": "成员", "content": "第一天"},
            {"timestamp": int(datetime(2026, 7, 11, 8, 15).timestamp()), "sender": "成员", "content": "第二天"},
        ]
        text = build_chat_text("测试群", "跨天", messages, 100, "speaker", "成员")
        self.assertIn("[2026-07-10 23:30]", text)
        self.assertIn("[2026-07-11 08:15]", text)

    def test_cross_day_filter_includes_both_boundary_days(self):
        messages = [
            {"timestamp": int(datetime(2026, 7, 10, 23, 30).timestamp()), "content": "开始"},
            {"timestamp": int(datetime(2026, 7, 11, 8, 15).timestamp()), "content": "结束"},
        ]
        kept = filter_messages(
            messages,
            "2026-07-10",
            datetime(2026, 7, 10, 23, 0),
            datetime(2026, 7, 11, 9, 0),
        )
        self.assertEqual(len(kept), 2)

    def test_speaker_prompt_requires_full_period(self):
        prompt = build_prompt("记录", "speaker", "测试群", "成员", "7月10日 - 7月11日")
        self.assertIn("必须覆盖整个时间范围", prompt)
        self.assertIn("# 7月10日 - 7月11日 测试群 - 成员 发言总结", prompt)


if __name__ == "__main__":
    unittest.main()
