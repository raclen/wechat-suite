"""Export a WeChat 4.x conversation through wx-cli.

The adapter keeps the compact JSON contract formerly produced by
wechat-decrypt/export_chat.py so the summarization pipeline stays unchanged.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


class WxCliError(RuntimeError):
    """Raised when wx-cli cannot be found, initialized, or queried."""


def find_wx_cli(configured_path: str = "") -> Path:
    candidates: list[str] = []
    if configured_path:
        candidates.append(configured_path)
    if os.environ.get("WX_CLI_PATH"):
        candidates.append(os.environ["WX_CLI_PATH"])

    for name in ("wx", "wx.exe", "wx-windows-x86_64.exe"):
        resolved = shutil.which(name)
        if resolved:
            candidates.append(resolved)

    for raw in candidates:
        path = Path(raw).expanduser()
        if path.is_file():
            return path.resolve()

    raise WxCliError(
        "未找到 wx-cli。请先运行 `npm install -g @jackwener/wx-cli`，"
        "或在 config.yaml 的 wechat.wx_cli_path 中填写 wx.exe 的完整路径。"
    )


def _run_json(command: list[str]) -> dict[str, Any]:
    completed = subprocess.run(
        command,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        hint = ""
        lowered = detail.lower()
        if (
            "init" in lowered
            or "config" in lowered
            or "key" in lowered
            or "密钥" in detail
            or "解密" in detail
        ):
            hint = "\n请保持微信已登录，在管理员 PowerShell 中先运行 `wx init`。"
        raise WxCliError(f"wx-cli 导出失败（退出码 {completed.returncode}）：\n{detail}{hint}")

    try:
        value = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise WxCliError(
            "wx-cli 没有返回有效 JSON。请确认安装的是最新版，并检查 `wx history --help`。\n"
            f"输出：{completed.stdout[:500]}"
        ) from exc
    if not isinstance(value, dict):
        raise WxCliError("wx-cli 返回了不支持的 JSON 结构")
    return value


def normalize_history(payload: dict[str, Any], requested_chat: str) -> dict[str, Any]:
    """Convert wx history --json output to the legacy compact export schema."""
    body = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    if "messages" in body:
        raw_messages = body["messages"]
    elif "results" in body:
        raw_messages = body["results"]
    else:
        raw_messages = []
    if not isinstance(raw_messages, list):
        raise WxCliError("wx-cli JSON 中缺少 messages 数组")

    messages: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_messages, 1):
        if not isinstance(raw, dict):
            continue
        timestamp = raw.get("timestamp") or raw.get("create_time")
        if not timestamp:
            continue
        message: dict[str, Any] = {
            "local_id": raw.get("local_id", index),
            "timestamp": int(timestamp),
            "sender": raw.get("sender") or raw.get("sender_display") or "me",
        }
        msg_type = raw.get("type") or raw.get("msg_type") or "text"
        if msg_type != "text":
            message["type"] = msg_type
        content = raw.get("content")
        if content is not None:
            message["content"] = str(content)
        for key in ("url", "sender_username", "sender_contact_display", "sender_group_nickname"):
            if raw.get(key) not in (None, ""):
                message[key] = raw[key]
        messages.append(message)

    messages.sort(key=lambda item: item["timestamp"])
    output: dict[str, Any] = {
        "chat": body.get("chat") or requested_chat,
        "username": body.get("username") or "",
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "messages": messages,
    }
    if body.get("is_group") or body.get("chat_type") == "group":
        output["is_group"] = True
    if isinstance(body.get("meta"), dict):
        output["source_meta"] = body["meta"]
    return output


def export_chat(
    chat_name: str,
    output_path: Path,
    wx_cli_path: str = "",
    limit: int = 100_000,
) -> dict[str, Any]:
    executable = find_wx_cli(wx_cli_path)
    payload = _run_json([
        str(executable),
        "history",
        chat_name,
        "--limit",
        str(limit),
        "--json",
    ])
    output = normalize_history(payload, chat_name)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    return output
