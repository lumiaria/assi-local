"""An in-memory conversation. Only explicit settings and exports persist."""
from __future__ import annotations

import shlex

from . import cards
from . import interface_language as ui
from .interface_language import tr
from .ollama import LocalModel, conversation
from .settings import Settings


def _path(text):
    if not text or len(text.splitlines()) != 1 or "\0" in text:
        raise ValueError(tr("请输入单个路径"))
    if text.startswith(("'", '"')):
        parts = shlex.split(text)
        if len(parts) != 1:
            raise ValueError(tr("请输入单个路径"))
        return parts[0]
    return text


def help_text():
    return "\n".join((
        tr("输入问题并按 Enter。F7 查找操作，F9 选择界面语言。"),
        "/models                 " + tr("查看可用的本地模型"),
        "/model NAME             " + tr("选择模型，开始新对话"),
        "/cards TEXT             " + tr("将粘贴的资料制成三语草稿"),
        "/cards @PATH            " + tr("读取指定的 .txt 或 .md 文件并制卡"),
        "/drafts                 " + tr("查看最近的卡片和原文引句"),
        "/export PATH.tsv        " + tr("导出到新文件，不会自动同步"),
        "/language en|de|zh      " + tr("设置界面语言并记住选择"),
        "/theme paper|bauhaus    " + tr("切换浅色或深色"),
        "/new                    " + tr("清空对话和卡片草稿"),
        "/quit                   " + tr("退出"),
        "",
        tr("本次会话不保存聊天或卡片。需要保留的卡片请先导出。"),
        tr("导出前请核对事实和三种语言。"),
    ))


class Session:
    def __init__(self, preferred="", model=None):
        self.model = model or LocalModel()
        self.settings = Settings()
        self.preferred = preferred or self.settings.model
        self.history = []
        self.batch = None

    def begin(self):
        self.model.begin()

    def cancel(self):
        self.model.cancel()

    def select(self):
        if not self.model.name:
            self.model.select(self.preferred)
        return self.model.name

    def study(self, text, progress=lambda index, total: None):
        self.select()
        result = cards.generate(self.model, text, progress)
        self.model.check()
        if not result.cards:
            raise ValueError(result.summary() + "\n" + tr("没有符合要求的草稿。原有草稿保持不变。"))
        self.batch = result
        return cards.review(result)

    def drafts(self):
        if self.batch is None:
            raise ValueError(tr("没有可导出的草稿"))
        return self.batch

    def chat(self, prompt, write=lambda text: None):
        self.select()
        messages = conversation(self.history, prompt, self.model.ctx)
        answer = self.model.generate(messages, write=write)
        self.model.check()
        self.history = [*self.history[-15:], (prompt, answer)]
        return answer

    def handle(self, value, write=lambda text: None, progress=lambda index, total: None):
        text = value.strip()
        if not text:
            return ""
        requested = ui.request(text)
        if requested is not None:
            return ui.change(requested)
        if not text.startswith("/"):
            return self.chat(text, write)
        words = text.split(maxsplit=1)
        head, tail = words[0], words[1] if len(words) == 2 else ""
        if head == "/help" and not tail:
            return help_text()
        if head == "/new" and not tail:
            self.batch = None
            self.history.clear()
            return tr("已清空对话和草稿")
        if head == "/models" and not tail:
            names = self.model.models()
            if not names:
                return tr("还没有本地模型。请先用 Ollama 安装聊天模型。")
            return "\n".join(f"{i:2d}  {name}" + (" ✓" if name == (self.model.name or self.preferred) else "")
                             for i, name in enumerate(names, 1)) + "\n\n/model NAME"
        if head == "/model" and tail and len(text.splitlines()) == 1:
            previous = (self.model.name, self.model.ctx, self.model.thinking)
            try:
                name = self.model.select(tail, explicit=True)
                self.model.check()
                self.settings.change(model=name)
            except Exception:
                self.model.name, self.model.ctx, self.model.thinking = previous
                raise
            self.preferred = name
            self.history.clear()
            return tr("已选择 {0}，对话上下文已清空。", name)
        if head == "/theme":
            if not tail:
                return self.settings.colors + " · /theme bauhaus | paper | forest"
            self.settings.change(colors=tail)
            return tr("已切换配色 · {0}", self.settings.colors)
        if head == "/cards" and tail:
            material = cards.read_source(_path(tail[1:].strip())) if tail.startswith("@") else tail
            return self.study(material, progress)
        if head == "/drafts" and not tail:
            return cards.review(self.drafts())
        if head == "/export" and tail:
            return cards.export(self.drafts(), _path(tail))
        raise ValueError(tr("未知指令或参数，输入 /help 查看用法。"))
