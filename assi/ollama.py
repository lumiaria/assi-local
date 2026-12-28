"""Small streaming client. Inference is restricted to local, installed models."""
from __future__ import annotations

import http.client
import json
import re
import socket
import threading
from typing import Callable

from .interface_language import tr


class Cancelled(Exception):
    pass


class Unavailable(RuntimeError):
    pass


def clean(text):
    """Treat model and document content as text, never terminal control codes."""
    return "".join(ch for ch in str(text) if ch.isprintable() or ch in "\t\n")


def _safe(row):
    return not any(row.get(k) for k in ("remote_host", "remote_model"))


def _read(stream, limit=8 << 20):
    raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise Unavailable(tr("本地模型返回的数据过长"))
    parsed = json.loads(raw)
    if not isinstance(parsed, dict) or parsed.get("error"):
        raise Unavailable(tr("本地模型未返回有效结果"))
    return parsed


class LocalModel:
    """One foreground operation at a time. Stop closes only our HTTP request."""
    def __init__(self, port=11434):
        self.port = port
        self.stopped = threading.Event()
        self._active = None
        self._lock = threading.Lock()
        self.name = ""
        self.ctx = 0
        self.thinking = False

    def begin(self):
        self.stopped.clear()

    def cancel(self):
        self.stopped.set()
        with self._lock:
            connection = self._active
            if connection and connection.sock:
                try:
                    connection.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def check(self):
        if self.stopped.is_set():
            raise Cancelled

    def _request(self, path, body=None, *, consume=_read, timeout=5):
        self.check()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        with self._lock:
            self._active = connection
        try:
            self.check()
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
            connection.request("POST" if raw else "GET", path, body=raw, headers={"Content-Type": "application/json"})
            with connection.getresponse() as response:
                self.check()
                if response.status != 200:
                    raise Unavailable(tr("本地模型服务返回 HTTP {0}", response.status))
                value = consume(response)
                self.check()
                return value
        except (OSError, ValueError, RecursionError, http.client.HTTPException, Unavailable) as exc:
            self.check()
            if isinstance(exc, Unavailable):
                raise
            raise Unavailable(tr("无法连接本地 Ollama，请检查服务并重试")) from None
        finally:
            with self._lock:
                self._active = None
            connection.close()

    def models(self):
        values = self._request("/api/tags").get("models")
        if type(values) is not list:
            raise Unavailable(tr("本地模型未返回有效结果"))
        names = []
        for row in values:
            if not isinstance(row, dict) or not _safe(row):
                continue
            name = row.get("name")
            if (isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9:._/-]{0,199}", name)
                    and "cloud" not in name.lower() and name not in names):
                names.append(name)
        return names

    def select(self, preferred="", *, explicit=False):
        names = self.models()
        if not names:
            raise Unavailable(tr("还没有本地模型。请先用 Ollama 安装聊天模型。"))
        name = preferred or names[0]
        if explicit and name.isdecimal() and len(name) < 6 and 1 <= int(name) <= len(names):
            name = names[int(name)-1]
        if name not in names:
            if preferred:
                raise Unavailable(tr("所选模型不可用。用 /models 查看可用模型。"))
            name = names[0]
        info = self._request("/api/show", {"model": name}, timeout=15)
        caps = info.get("capabilities") or []
        if not _safe(info) or not isinstance(caps, list) or (caps and "completion" not in caps):
            raise Unavailable(tr("请选择本地聊天模型"))
        data = info.get("model_info") or {}
        if not isinstance(data, dict):
            raise Unavailable(tr("本地模型未返回有效结果"))
        architecture = data.get("general.architecture")
        limit = data.get(f"{architecture}.context_length", 8192)
        if type(limit) is not int or limit < 4096:
            raise Unavailable(tr("模型上下文需要至少 4096 个 token"))
        self.name = name
        self.ctx = min(16384, limit)
        self.thinking = "thinking" in caps
        return name

    def generate(self, messages, *, output=1536, schema=None,
                 write: Callable[[str], None] = lambda _: None):
        self.check()
        if not self.name:
            raise Unavailable(tr("请选择本地聊天模型"))
        body = {"model": self.name, "messages": messages, "stream": True,
                "keep_alive": "2m", "options": {"num_ctx": self.ctx, "num_predict": output}}
        if self.thinking:
            body["think"] = False
        if schema is not None:
            body["format"] = schema
            body["options"]["temperature"] = 0

        def receive(response):
            text, total = [], 0
            while True:
                self.check()
                line = response.readline((2 << 20) + 1)
                total += len(line)
                if not line or len(line) > 2 << 20 or total > 24 << 20:
                    raise Unavailable(tr("本地模型结果不完整，请重试"))
                if not line.strip():
                    continue
                obj = json.loads(line)
                if not isinstance(obj, dict) or obj.get("error") or not _safe(obj):
                    raise Unavailable(tr("本地模型未返回有效结果"))
                message = obj.get("message", {})
                if not isinstance(message, dict) or message.get("tool_calls"):
                    raise Unavailable(tr("此版本只接收文本回答"))
                part = message.get("content", "")
                if not isinstance(part, str):
                    raise Unavailable(tr("本地模型未返回有效结果"))
                part = clean(part)
                if part:
                    text.append(part)
                    write(part)
                if obj.get("done") is True:
                    if obj.get("done_reason") == "length" or not "".join(text).strip():
                        raise Unavailable(tr("本地模型结果不完整，请重试"))
                    return "".join(text).strip()
        return self._request("/api/chat", body, consume=receive, timeout=180)


def conversation(history, prompt, context):
    """Keep complete user/assistant turns under a conservative UTF-8 byte budget."""
    remaining = context - 1536 - 640 - len(prompt.encode("utf-8"))
    if remaining < 0:
        raise ValueError(tr("消息过长。请缩短消息，或用 /cards 分段处理资料。"))
    kept = []
    for user, assistant in reversed(history):
        cost = len((user + assistant).encode("utf-8")) + 80
        if cost > remaining:
            break
        remaining -= cost
        kept.append((user, assistant))
    messages = []
    for user, assistant in reversed(kept):
        messages.extend([{"role": "user", "content": user}, {"role": "assistant", "content": assistant}])
    messages.append({"role": "user", "content": prompt})
    return messages
