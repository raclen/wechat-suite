"""Cross-platform conversation export backend selection."""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from wx_cli_exporter import WxCliError, export_chat as export_with_wx_cli


class ChatExportError(RuntimeError):
    pass


def _request_json(base_url: str, path: str, params: dict | None = None, body: dict | None = None) -> dict:
    url = base_url.rstrip("/") + path
    if params:
        url += "?" + urlencode(params)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=90) as response:
            value = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise ChatExportError(f"WeChatDataAnalysis API {path} 返回 {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise ChatExportError(f"无法连接 WeChatDataAnalysis API: {exc}") from exc
    if not isinstance(value, dict):
        raise ChatExportError(f"WeChatDataAnalysis API {path} 返回了无效结构")
    return value


def _backend_executable() -> Path | None:
    if not sys_platform_windows():
        return None
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if not local_app_data:
        return None
    path = Path(local_app_data) / "Programs" / "WeChatDataAnalysis" / "resources" / "backend" / "wechat-backend.exe"
    return path if path.is_file() else None


def sys_platform_windows() -> bool:
    return os.name == "nt"


def _legacy_python(decrypt_repo: Path) -> Path:
    candidates = (
        decrypt_repo / ".venv" / "Scripts" / "python.exe",
        decrypt_repo / ".venv" / "bin" / "python3",
        decrypt_repo / ".venv" / "bin" / "python",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise ChatExportError(f"wechat-decrypt 虚拟环境不存在: {decrypt_repo / '.venv'}")


def export_with_legacy(chat_name: str, output_path: Path, decrypt_repo: Path) -> dict[str, Any]:
    script = decrypt_repo / "export_chat.py"
    if not script.is_file():
        raise ChatExportError(f"wechat-decrypt 导出脚本不存在: {script}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [str(_legacy_python(decrypt_repo)), str(script), chat_name, str(output_path)]
    try:
        subprocess.run(command, cwd=str(decrypt_repo), check=True)
    except subprocess.CalledProcessError as exc:
        raise ChatExportError(f"wechat-decrypt 导出失败，退出码: {exc.returncode}") from exc
    try:
        result = json.loads(output_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ChatExportError(f"wechat-decrypt 未生成有效 JSON: {output_path}") from exc
    result["source_meta"] = {"backend": "wechat-decrypt"}
    return result


def ensure_api(base_url: str) -> None:
    try:
        _request_json(base_url, "/api/health")
        return
    except ChatExportError:
        pass

    executable = _backend_executable()
    if executable is None:
        raise ChatExportError(
            "WeChatDataAnalysis 后端未运行且未找到安装目录。"
            "请安装 WeChatDataAnalysis，或将 wechat.export_backend 改为 wx-cli。"
        )
    flags = 0
    if sys_platform_windows():
        flags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
    subprocess.Popen(
        [str(executable)],
        cwd=str(executable.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    for _ in range(40):
        time.sleep(0.25)
        try:
            _request_json(base_url, "/api/health")
            return
        except ChatExportError:
            continue
    raise ChatExportError("WeChatDataAnalysis 后端启动超时")


def _sessions(base_url: str, limit: int = 1000) -> list[dict[str, Any]]:
    payload = _request_json(base_url, "/api/chat/sessions", {
        "limit": limit,
        "include_hidden": "true",
        "include_official": "true",
        "source": "decrypted",
    })
    sessions = payload.get("sessions")
    if not isinstance(sessions, list):
        raise ChatExportError("WeChatDataAnalysis 尚未生成可读会话数据")
    return [item for item in sessions if isinstance(item, dict)]


def refresh_decrypted_databases(base_url: str) -> None:
    detection = _request_json(base_url, "/api/wechat-detection")
    accounts = (detection.get("data") or {}).get("accounts") or []
    if not accounts:
        raise ChatExportError("未检测到微信数据账户")
    db_storage_path = accounts[0].get("data_dir")
    if not db_storage_path:
        raise ChatExportError("未检测到微信数据目录")
    db_storage_path = str(Path(db_storage_path) / "db_storage")
    keys = _request_json(base_url, "/api/get_keys", {"db_storage_path": db_storage_path})
    db_key = (keys.get("data") or {}).get("db_key")
    if not db_key:
        raise ChatExportError(f"WeChatDataAnalysis 未能提取数据库密钥: {keys.get('errmsg', '')}")
    result = _request_json(base_url, "/api/decrypt", body={
        "key": db_key,
        "db_storage_path": db_storage_path,
    })
    if result.get("failure_count", 0) and not result.get("success_count"):
        raise ChatExportError(f"WeChatDataAnalysis 解密失败: {result.get('message', '')}")


def _resolve_session(sessions: list[dict[str, Any]], chat_name: str) -> dict[str, Any]:
    needle = chat_name.strip().casefold()
    exact = [s for s in sessions if needle in {
        str(s.get("name", "")).strip().casefold(),
        str(s.get("username", "")).strip().casefold(),
        str(s.get("id", "")).strip().casefold(),
    }]
    if len(exact) == 1:
        return exact[0]
    partial = [s for s in sessions if needle and (
        needle in str(s.get("name", "")).casefold()
        or needle in str(s.get("username", "")).casefold()
    )]
    if len(partial) == 1:
        return partial[0]
    if not exact and not partial:
        raise ChatExportError(f"找不到会话: {chat_name}")
    matches = exact or partial
    names = "、".join(str(item.get("name") or item.get("username")) for item in matches[:8])
    raise ChatExportError(f"会话名称不唯一，请使用完整名称或 wxid: {names}")


def _normalize_api_message(raw: dict[str, Any], index: int) -> dict[str, Any] | None:
    timestamp = raw.get("createTime") or raw.get("timestamp")
    if not timestamp:
        return None
    message: dict[str, Any] = {
        "local_id": raw.get("localId") or raw.get("local_id") or index,
        "timestamp": int(timestamp),
        "sender": raw.get("senderDisplayName") or raw.get("senderUsername") or "me",
    }
    render_type = raw.get("renderType") or raw.get("type") or "text"
    if render_type != "text" and render_type != 1:
        message["type"] = str(render_type)
    content = raw.get("content")
    if content not in (None, ""):
        message["content"] = str(content)
    for source, target in (
        ("url", "url"),
        ("senderUsername", "sender_username"),
    ):
        if raw.get(source) not in (None, ""):
            message[target] = raw[source]
    return message


def export_with_api(chat_name: str, output_path: Path, base_url: str, limit: int) -> dict[str, Any]:
    ensure_api(base_url)
    try:
        sessions = _sessions(base_url)
    except ChatExportError:
        refresh_decrypted_databases(base_url)
        sessions = _sessions(base_url)
    session = _resolve_session(sessions, chat_name)

    username = str(session.get("username") or session.get("id"))
    messages: list[dict[str, Any]] = []
    offset = 0
    page_size = min(1000, limit)
    while len(messages) < limit:
        payload = _request_json(base_url, "/api/chat/messages", {
            "username": username,
            "limit": min(page_size, limit - len(messages)),
            "offset": offset,
            "order": "asc",
            "source": "decrypted",
        })
        page = payload.get("messages") or []
        if not page:
            break
        for raw in page:
            if isinstance(raw, dict):
                normalized = _normalize_api_message(raw, len(messages) + 1)
                if normalized:
                    messages.append(normalized)
        offset += len(page)
        # The backend currently caps a page at 500 even when a larger limit is
        # requested, so hasMore is the authoritative pagination signal.
        if not payload.get("hasMore"):
            break

    messages.sort(key=lambda item: item["timestamp"])
    output: dict[str, Any] = {
        "chat": session.get("name") or chat_name,
        "username": username,
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "messages": messages,
        "source_meta": {"backend": "wechat-data-analysis", "source": "decrypted"},
    }
    if session.get("isGroup") or username.endswith("@chatroom"):
        output["is_group"] = True
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def export_chat(
    chat_name: str,
    output_path: Path,
    backend: str = "auto",
    api_url: str = "http://127.0.0.1:10392",
    wx_cli_path: str = "",
    decrypt_repo: Path | None = None,
    limit: int = 100_000,
) -> dict[str, Any]:
    selected = backend.strip().lower()
    if selected == "auto":
        if not sys_platform_windows():
            selected = "legacy"
        else:
            try:
                ensure_api(api_url)
            except ChatExportError:
                selected = "wx-cli"
            else:
                return export_with_api(chat_name, output_path, api_url, limit)
    if selected in ("legacy", "wechat-decrypt"):
        repo = decrypt_repo or Path(__file__).resolve().parent.parent / "wechat-decrypt"
        return export_with_legacy(chat_name, output_path, repo.resolve())
    if selected in ("api", "wechat-data-analysis"):
        return export_with_api(chat_name, output_path, api_url, limit)
    if selected != "wx-cli":
        raise ChatExportError(f"不支持的导出后端: {backend}")
    try:
        return export_with_wx_cli(chat_name, output_path, wx_cli_path, limit)
    except WxCliError as exc:
        raise ChatExportError(str(exc)) from exc
