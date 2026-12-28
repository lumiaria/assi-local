"""An offline, searchable menu. Confirming a row only stages a draft."""
from __future__ import annotations

from dataclasses import dataclass
import unicodedata

from prompt_toolkit.filters import Condition
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import HSplit, Window
from prompt_toolkit.layout.controls import UIContent, UIControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.mouse_events import MouseButton, MouseEventType
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import TextArea

from .interface_language import tr
from .dialogs import dialog
from .terminal_view import fit


@dataclass(frozen=True)
class Action:
    title: str
    hint: str
    draft: str
    aliases: str = ""


ACTIONS = (
    ("学习卡片", "粘贴原文或填写文件路径", "/cards ", "anki study lernkarten 学习"),
    ("最近的卡片", "查看待核对的内容", "/drafts", "drafts cards Entwürfe"),
    ("导出卡片", "写入新的 Anki TSV 文件", "/export ", "export anki tsv"),
    ("本地模型", "列出本机 Ollama 模型", "/models", "select choose modell"),
    ("切换模型", "输入名称或编号", "/model ", "model modell"),
    ("新对话", "清空当前对话和卡片草稿", "/new", "chat reset neu"),
    ("包豪斯深色", "石墨色背景", "/theme bauhaus", "theme dark dunkel"),
    ("包豪斯浅色", "暖白色背景", "/theme paper", "theme light hell"),
    ("操作指南", "查看命令和快捷键", "/help", "help hilfe"),
)

LANGUAGE = (
    Action("English", "Switch interface language", "/language en", "语言 英文 英语 language Sprache Englisch"),
    Action("简体中文", "切换界面语言", "/language zh", "语言 中文 language Chinese Sprache Chinesisch"),
    Action("Deutsch", "Oberflächensprache ändern", "/language de", "语言 德语 德文 language German Sprache"),
)


def shortcuts():
    return tuple(Action(tr(name), tr(hint), draft, aliases + " " + name)
                 for name, hint, draft, aliases in ACTIONS) + LANGUAGE


def _fold(value):
    return unicodedata.normalize("NFKC", value).casefold()


def matches(items, query):
    tokens = tuple(dict.fromkeys(_fold(query[:240]).split()))
    if not tokens:
        return items
    hits = []
    for row in items:
        title = _fold(row.title)
        haystack = " ".join((title, _fold(row.hint), _fold(row.aliases), _fold(row.draft)))
        if all(part in haystack for part in tokens):
            rank = (title != " ".join(tokens), not title.startswith(tokens[0]),
                    sum(part not in title for part in tokens))
            hits.append((rank, row))
    return tuple(row for _, row in sorted(hits, key=lambda match: match[0]))


class QuickMenu(UIControl):
    def __init__(self, ui):
        self.ui = ui
        self.all = shortcuts()
        self.rows = self.all
        self.index = self.offset = 0
        self.page = 6
        self.press = None
        self.editor = TextArea(prompt=tr(" 搜索   "), multiline=False, height=1, wrap_lines=False,
                               focus_on_click=True, style="class:palette.query")
        self.editor.buffer.on_text_changed += self.filter
        self.editor.control.key_bindings = kb = KeyBindings()

        @kb.add("up", eager=True)
        @kb.add("down", eager=True)
        @kb.add("pageup", eager=True)
        @kb.add("pagedown", eager=True)
        def move(event):
            name = event.key_sequence[-1].key.value
            self.move({"up": -1, "down": 1, "pageup": -self.page, "pagedown": self.page}[name])

        @kb.add("enter", eager=True)
        @kb.add("c-j", eager=True)
        def choose(event):
            self.choose()

        selected = Condition(lambda: self.editor.buffer.selection_state is not None)

        @kb.add("delete", filter=selected, eager=True)
        @kb.add("backspace", filter=selected, eager=True)
        def delete_selection(event):
            self.editor.buffer.cut_selection()

        @kb.add(Keys.Any, filter=selected)
        def replace_selection(event):
            if event.data.isprintable():
                self.editor.buffer.cut_selection()
                self.editor.buffer.insert_text(event.data)

        @kb.add("c-a", eager=True)
        def select(event):
            buf = self.editor.buffer
            buf.exit_selection()
            if buf.text:
                buf.cursor_position = 0
                buf.start_selection()
                buf.cursor_position = len(buf.text)

    def filter(self, buf):
        self.index = self.offset = 0
        self.press = None
        self.rows = matches(self.all, buf.text) if len(buf.text) <= 240 else ()

    def move(self, steps):
        self.press = None
        self.index = max(0, min(self.index + steps, len(self.rows) - 1))

    def choose(self):
        ui = self.ui
        if not self.rows or ui.modal != "actions" or ui.menu is not self:
            return
        row = self.rows[self.index]
        if ui.input.text:
            ui.notify(tr("先发送或清空当前输入"))
            return
        if row not in shortcuts() or ui.busy:
            ui.notify(tr("任务正在运行"))
            return
        ui.close_modal()
        ui.insert_command(row.draft)

    def info(self):
        if self.ui.input.text:
            return [("class:dialog.warning", tr("仅可浏览，草稿已保留"))]
        n = len(self.rows)
        if n:
            head = f" {self.index+1}/{n}    "
            room = min(self.ui.view.width, 72) - 7 - len(head)
            return [("class:dialog.hint", head), ("class:dialog.current", fit(self.rows[self.index].draft, room))]
        return [("class:dialog.hint", tr("输入不超过 240 个字符的关键词"))]

    def show(self):
        options = Window(self, height=Dimension(min=1, preferred=7, max=7),
                         wrap_lines=False, always_hide_cursor=True)
        self.ui.show_modal(dialog(
            tr("快速操作"), HSplit([self.editor, options]),
            [(tr("填入草稿"), self.choose), (tr("返回"), self.ui.close_modal)], info=self.info, width=72,
            help_text=tr("↑↓ 选择    Enter 填入    Esc 返回    不会自动执行"),
            compact_help=tr("↑↓ 选择   Enter 填入   Esc 返回")), "actions")

    def create_content(self, width, height):
        self.page = max(1, height)
        self.offset = max(0, min(self.offset, self.index, len(self.rows) - self.page),
                          self.index - self.page + 1)
        if not self.rows:
            return UIContent(get_line=lambda i: [("class:dialog.hint", fit(tr("没有匹配项，换个关键词试试"), width))],
                             line_count=1, show_cursor=False)
        def line(i):
            pos = self.offset + i
            item = self.rows[pos]
            active = self.index == pos
            title = fit(item.title, max(0, width - 4))
            name = (" › " if active else "   ") + title
            extra = max(0, width - get_cwidth(name) - 3)
            hint = fit(item.hint, extra) + " " if extra > 8 else ""
            style = "class:dialog.selected"
            return [(style if active else "class:dialog.body", name),
                    (style if active else "class:dialog.hint",
                     " " * max(0, width-get_cwidth(name+hint)) + hint)]
        return UIContent(get_line=line, line_count=min(len(self.rows)-self.offset, self.page), show_cursor=False)

    def mouse_handler(self, event):
        if event.event_type in (MouseEventType.SCROLL_UP, MouseEventType.SCROLL_DOWN):
            self.move(-1 if event.event_type == MouseEventType.SCROLL_UP else 1)
        elif event.button == MouseButton.LEFT:
            pos = event.position.y + self.offset
            if not 0 <= pos < len(self.rows):
                self.press = None
                return
            if event.event_type == MouseEventType.MOUSE_DOWN:
                self.index = self.press = pos
                self.ui.app.layout.focus(self.editor)
            elif event.event_type == MouseEventType.MOUSE_UP:
                pressed, self.press = self.press, None
                if pressed == pos == self.index:
                    self.choose()
        self.ui.app.invalidate()
