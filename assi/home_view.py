"""Responsive start screen. Examples are controls, never transcript content."""
from __future__ import annotations

from prompt_toolkit.formatted_text import fragment_list_width
from prompt_toolkit.layout.controls import UIContent, UIControl
from prompt_toolkit.utils import get_cwidth

from .terminal_view import fit
from .interface_language import tr


def _pad(size):
    return ("", " " * max(0, size))


def _center(row, width):
    return [_pad((width - fragment_list_width(row)) // 2), *row]


# The mark is drawn on a half-cell grid. No powerline font, terminal image
# support, or text in the copyable conversation is needed.
def _ink(role, cells):
    # Full cells use the background so line spacing and text hinting cannot
    # cut the solid shapes into stripes in terminals with a tall line height.
    from itertools import groupby
    for full, run in groupby(cells, key=lambda mark: mark == "█"):
        value = "".join(run)
        yield ("class:paint." + role, " " * len(value)) if full else ("class:shape." + role, value)


def _mark():
    disk = ("  ████  ", " ██████ ", "████████", "████████",
            "████████", "████████", " ██████ ", "  ████  ")
    triangle = tuple(" " * (7-i) + "█" * (i+1) for i in range(8))
    square = ("████████",) * 8
    letters = (
        ("  ███  ", " █████ ", "██   ██", "██   ██", "███████", "███████", "██   ██", "██   ██"),
        (" ██████", "███████", "██     ", "██████ ", " ██████", "     ██", "███████", "██████ "),
        ("██",) * 8,
    )
    def block(lines, i):
        pixels = (" ", "▄", "▀", "█")
        return "".join(pixels[2 * (a != " ") + (b != " ")] for a, b in zip(lines[i], lines[i+1]))

    for n in range(0, 8, 2):
        word = "  ".join(block(letters[k], n) for k in (0, 1, 1, 2))
        yield [*_ink("red", block(disk, n)), _pad(1), *_ink("gold", block(triangle, n)),
               _pad(1), *_ink("blue", block(square, n)), _pad(4), *_ink("word", word)]


MARK = tuple(_mark())


def _actions(view):
    ui = view.ui
    for ink, icon, title, prompt, example in (
        ("red", "●", "对话", "试试本地模型", "为什么更长的摆摆动得更慢？"),
        ("blue", "■", "学习", "制卡并核对原文", "/cards "),
        ("gold", "▲", "模型", "查看本地模型", "/models"),
    ):
        value = tr(example)
        callback = view.click(lambda text=value: ui.insert_command(text), target=title)
        yield ("class:shape." + ink, icon, tr(title), tr(prompt), callback)


def _tile(ink, icon, title, prompt, action, width, row):
    body = "class:tile"
    if row == 1:
        parts = [(body, "  "), (body + " " + ink, icon), ("class:tile.title", "  " + title)]
    elif row == 3:
        parts = [("class:tile.hint", "  " + fit(prompt, width - 3))]
    else:
        parts = []
    parts.append((body, " " * (width - fragment_list_width(parts))))
    return [(style, text, action) for style, text in parts]


def rows(view, width, height):
    """Return no more than the real viewport. Never hide the composer."""
    if width < 4 or height < 1:
        return []
    width -= 1
    actions = list(_actions(view))
    tiles = bool(actions) and width >= 73 and height >= 14
    roomy = width >= 40 and height >= 13
    banner = width >= 61 and height >= 16
    result = []
    if banner:
        result.extend(_center(line, width) for line in MARK)
        result.extend([[], []])
    if height >= 6:
        title = tr("今天想处理什么？") if width >= 24 else tr("选择任务")
        result.append(_center([("class:home.title", fit(title, width))], width))
        result.append([])
    if tiles:
        spacing = 2 if width >= 76 else 1
        size = min(28, (width - 2*spacing - 2)//3)
        for i in range(5):
            line = []
            for item in actions:
                if line:
                    line.append(_pad(spacing))
                line.extend(_tile(*item, size, i))
            result.append(_center(line, width))
    else:
        size = min(46, width - 2)
        for i, (ink, icon, title, prompt, callback) in enumerate(actions):
            if i and roomy:
                result.append([])
            if size < 22:
                line = [("class:body " + ink, icon, callback), ("class:body bold", " " + fit(title, size-2), callback)]
            else:
                label = "  " + title + "   "
                detail = fit(prompt, size - get_cwidth(label) - 5)
                line = [("class:tile", "  ", callback), ("class:tile " + ink, icon, callback),
                        ("class:tile.title", label, callback), ("class:tile.hint", detail, callback)]
                line.append(("class:tile", " " * max(0, size-fragment_list_width(line)), callback))
            left = (width - max(6 if size < 22 else size, fragment_list_width(line))) // 2
            result.append([_pad(left), *line])
    if height >= len(result) + 2 and width >= 22:
        result.append([])
        quick = view.click(view.ui.quick_menu)
        row = [("class:home.key", tr("F7  快速操作"), quick)]
        if width >= 52:
            detail = tr("点击填入草稿，按 Enter 确认。")
            if fragment_list_width(row) + 4 + get_cwidth(detail) <= width:
                row.extend([("class:muted", "    "), ("class:muted", detail)])
        if fragment_list_width(row) <= width:
            result.append(_center(row, width))
    # Start slightly above the optical centre of large, empty terminals.
    return ([[]] * max(0, (height - len(result))*2//5) + result)[:height]


class HomeControl(UIControl):
    def __init__(self, view):
        self.view = view
        self.lines = []

    def create_content(self, width, height):
        self.lines = rows(self.view, width, height)
        lines = self.lines
        return UIContent(get_line=lambda i: lines[i], line_count=len(lines), show_cursor=False)

    def mouse_handler(self, event):
        # Window has already translated terminal cells to character offsets.
        if 0 <= event.position.y < len(self.lines):
            pos = event.position.x
            for part in self.lines[event.position.y]:
                pos -= len(part[1])
                if pos < 0:
                    if len(part) == 3:
                        return part[2](event)
                    break
        self.view.pressed = None
        return NotImplemented
