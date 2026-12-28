"""Responsive local UI. Only the event loop touches the editor or layout."""
from __future__ import annotations

import asyncio
import threading

from prompt_toolkit.application import Application
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import fragment_list_width
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import (
    ConditionalContainer, Float, FloatContainer, HSplit, Layout, Window,
)
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.styles import DynamicStyle
from prompt_toolkit.widgets import TextArea

from . import __version__, interface_language as languages, theme
from .cli import message
from .dialogs import ChoiceList, dialog
from .home_view import HomeControl
from .interface_language import tr
from .ollama import clean
from .quick_menu import QuickMenu
from .terminal_view import TerminalView, fit, gap


def line(contents, style):
    return Window(FormattedTextControl(contents), height=1, wrap_lines=False,
                  always_hide_cursor=True, style="class:" + style)


class Terminal:
    def __init__(self, session, *, input=None, output=None):
        self.session = session
        self.busy = False
        self.notice = ""
        self.progress = ""
        self.modal = self.menu = None
        self.floats = []
        self.view = TerminalView(self)
        self.styles = {name: theme.style(p) for name, p in theme.PALETTES.items()}
        self.input = TextArea(
            prompt=" › ", multiline=True, height=lambda: self.composer_height(),
            wrap_lines=True, focus_on_click=True, style="class:input",
        )
        self.output = TextArea(
            read_only=True, focusable=False, multiline=True, scrollbar=True,
            wrap_lines=True, style="class:body",
        )
        self.home = HomeControl(self.view)
        welcome = Condition(lambda: not self.output.text and not self.busy)
        body = HSplit([
            line(self.header, "status"),
            ConditionalContainer(Window(self.home, always_hide_cursor=True), welcome),
            ConditionalContainer(self.output, ~welcome),
            line(self.status, "status"),
            self.input,
            line(self.footer, "footer"),
        ])
        self.app = Application(
            layout=Layout(FloatContainer(body, self.floats), focused_element=self.input),
            key_bindings=self.keys(), full_screen=True, mouse_support=True,
            style=DynamicStyle(lambda: self.styles[session.settings.colors]),
            color_depth=theme.truecolor(), input=input, output=output,
        )
        self.app.ttimeoutlen = .06
        self.app.timeoutlen = .12

    def composer_height(self):
        from prompt_toolkit.utils import get_cwidth
        columns = max(1, self.view.width - 4)
        lines = self.input.text.split("\n")
        # Never scan more content than the editor can display.
        height = 0
        for line_text in lines[:6]:
            height += 1 + get_cwidth(line_text[:6*columns]) // columns
            if height >= 6:
                break
        return Dimension(min=1, preferred=2, max=min(6, max(2, height)))

    def header(self):
        width = self.view.width
        label = "  assi-local " if width >= 32 else " assi "
        left = [("class:brand", label)]
        if width >= 32:
            left[:0] = [("class:shape.red", " ●"), ("class:shape.gold", " ▲"), ("class:shape.blue", " ■")]
        if width >= 48:
            left.append(("class:status.muted", __version__ + "   "))
        right = [("class:status.accent", " F9 " + languages.language().upper() + " ",
                  self.view.click(self.language_picker))]
        model = self.session.model.name or self.session.preferred or tr("本地模型")
        room = width - fragment_list_width(left + right) - 2
        if room > 5:
            left.append(("", fit(clean(model), room)))
        return gap(left, right, width)

    def footer(self):
        width = self.view.width
        if self.modal:
            return [("", fit(tr(" ↑↓ 选择   Enter 确认   Esc 返回") if width >= 40 else " ↑↓    Enter    Esc", width))]
        right = [("class:action", " " + (tr("Esc 停止") if self.busy else tr("Enter 发送")) + " ",
                  self.view.click(self.cancel if self.busy else self.send))]
        left = []
        for key, title, action in (
            ("F7", tr("操作"), self.quick_menu),
            ("F9", tr("语言"), self.language_picker),
            ("F1", tr("帮助"), self.help),
            ("Alt+Enter", tr("换行"), self.newline),
            ("PgUp/Dn", tr("翻页"), None),
        ):
            click = self.view.click(action) if action else None
            row = [("class:footer.key", " " + key), ("", " " + title + "  ")]
            if click is not None:
                row = [(*piece, click) for piece in row]
            if fragment_list_width(left + right + row) >= width:
                break
            left += row
        return gap(left, right, width)

    def status(self):
        note = self.notice or self.progress or (tr("生成中…") if self.busy else tr("就绪"))
        return [("class:status.warning" if self.notice else "class:status.accent",
                 "  " + fit(note, self.view.width - 3))]

    def notify(self, text):
        self.notice = text
        self.app.invalidate()

    def insert_command(self, text):
        if self.busy or self.input.text:
            self.notify(tr("任务正在运行") if self.busy else tr("先发送或清空当前输入"))
            return
        self.input.buffer.insert_text(text)
        self.notify("")

    def newline(self):
        self.input.buffer.insert_text("\n")

    def help(self):
        self.insert_command("/help")

    def show_modal(self, frame, kind):
        self.modal = kind
        self.view.pressed = None
        self.floats[:] = [Float(content=frame)]
        self.app.layout.focus(frame)
        self.app.invalidate()

    def close_modal(self):
        self.modal = self.menu = self.view.pressed = None
        self.floats.clear()
        self.app.layout.focus(self.input)
        self.app.invalidate()

    def quick_menu(self):
        if not self.modal:
            self.menu = QuickMenu(self)
            self.menu.show()

    def language_picker(self):
        if self.busy:
            self.notify(tr("任务正在运行"))
            return
        if self.modal:
            return

        def apply():
            self.close_modal()
            try:
                self.notify(languages.change(options.current_value))
            except (OSError, ValueError) as error:
                self.notify(message(error))

        options = ChoiceList(list(languages.LANGUAGES.items()), languages.language(), apply)
        self.show_modal(dialog(
            tr("界面语言"), options, [(tr("应用"), apply), (tr("取消"), self.close_modal)],
            width=56, info=tr("仅更改界面，保留对话和输入。"),
            help_text=tr("↑↓ 选择   Enter 应用   Esc 取消"),
        ), "language")

    def replace_output(self, value):
        # Bound rendering cost even on large study sessions. /drafts and /export
        # operate on the complete validated batch held by Session.
        if len(value) > 160000:
            value = tr("仅显示最近的内容，导出时保留所有通过格式检查的草稿。") + "\n\n" + value[-155000:]
        self.output.buffer.set_document(Document(value, cursor_position=len(value)), bypass_readonly=True)
        self.app.invalidate()

    def append(self, text):
        self.replace_output(self.output.text + text)

    def scroll(self, direction):
        buf = self.output.buffer
        rows = max(1, self.app.output.get_size().rows - 7)
        if direction < 0:
            buf.cursor_up(rows)
        else:
            buf.cursor_down(rows)

    def cancel(self):
        if self.busy:
            self.session.cancel()
            self.notify(tr("正在停止…"))

    def send(self):
        if self.modal:
            return
        if self.busy:
            self.notify(tr("任务正在运行"))
            return
        original = self.input.text
        text = original.strip()
        if not text:
            return
        self.input.buffer.reset()
        self.notice = self.progress = ""
        if text == "/quit":
            self.app.exit(result=0)
            return
        if languages.request(text) == "":
            self.language_picker()
            return
        if text == "/new":
            self.session.handle(text)
            self.replace_output("")
            self.notify(tr("已清空对话和草稿"))
            return
        self.session.begin()
        self.busy = True
        loop = asyncio.get_running_loop()
        start = self.output.text
        excerpt = clean(text) if len(text) <= 1400 else clean(text[:320]) + " …"
        title = ("\n\n" if start else "\n") + "  ›  " + excerpt + "\n\n  "
        self.append(title)

        def post(callback, *args):
            if self.app.is_running and not loop.is_closed():
                loop.call_soon_threadsafe(callback, *args)

        def progress(i, n):
            def update():
                self.progress = tr("正在处理第 {0}/{1} 段", i, n)
                self.app.invalidate()
            post(update)

        def finish(result, error):
            self.busy = False
            self.progress = ""
            if error is not None:
                self.replace_output(start)
                if not self.input.text:
                    self.input.buffer.insert_text(original)
                self.notify(message(error))
                return
            if languages.request(text) is not None or text.startswith("/theme "):
                self.replace_output(start)
                self.notify(clean(result))
            else:
                self.replace_output(start + title + clean(result))
                self.notify("")

        def worker():
            try:
                result = self.session.handle(text, lambda chunk: post(self.append, chunk), progress)
            except Exception as error:
                post(finish, "", error)
            else:
                post(finish, result, None)

        threading.Thread(target=worker, daemon=True, name="assi-local").start()

    def keys(self):
        keys = KeyBindings()
        normal = Condition(lambda: not self.modal)

        def bind(name, action):
            keys.add(name, filter=normal, eager=True)(lambda event: action())

        bind("f7", self.quick_menu)
        bind("f9", self.language_picker)
        bind("f1", self.help)
        bind("enter", self.send)
        bind("c-j", self.send)
        bind("pageup", lambda: self.scroll(-1))
        bind("pagedown", lambda: self.scroll(1))

        @keys.add("escape", "enter", filter=normal, eager=True)
        def newline(event):
            self.newline()

        @keys.add("escape")
        def escape(event):
            if self.modal:
                self.close_modal()
            elif self.busy:
                self.cancel()
            else:
                self.notify("")

        @keys.add("c-c", eager=True)
        def interrupt(event):
            if self.modal:
                self.close_modal()
            elif self.busy:
                self.cancel()
            elif self.input.text:
                self.input.buffer.reset()
                self.notify("")

        @keys.add("c-d", filter=normal, eager=True)
        def quit_if_empty(event):
            if self.busy:
                self.cancel()
            elif not self.input.text:
                self.app.exit(result=0)
            else:
                self.input.buffer.delete()

        return keys

    def run(self):
        try:
            return self.app.run()
        finally:
            if self.busy:
                self.session.cancel()
