"""Keyboard and mouse controls shared by the terminal's modal dialogs."""
from prompt_toolkit.application import get_app
from prompt_toolkit.data_structures import Point
from prompt_toolkit.filters import Condition, has_focus
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.key_binding.bindings.focus import focus_next, focus_previous
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import ConditionalContainer, HorizontalAlign, HSplit, VSplit, Window
from prompt_toolkit.layout.controls import FormattedTextControl, UIContent, UIControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.mouse_events import MouseButton, MouseEventType
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import Button, Frame

from .interface_language import tr


def _fit(text, width):
    """Keep both ends of a model tag visible and align by screen cells."""
    if width <= 0:
        return ""
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    if get_cwidth(text) > width:
        side = (width - 1) // 2
        left, right = "", ""
        for ch in text:
            if get_cwidth(left + ch) > width - 1 - side:
                break
            left += ch
        for ch in reversed(text):
            if get_cwidth(ch + right) > side:
                break
            right = ch + right
        text = left + "…" + right
    return text + " " * (width - get_cwidth(text))


class ChoiceList(UIControl):
    """The cursor previews a choice. Only explicit confirmation applies it."""
    def __init__(self, values, default, accept, *, details=None):
        self.values = values
        self.default = default
        self.index = next((i for i, (key, _) in enumerate(values) if key == default), 0)
        self.details = details or {}
        rows = min(9, len(values))
        self.window = Window(self, height=Dimension(min=1, preferred=rows, max=rows))
        self.keys = kb = KeyBindings()

        @kb.add("up")
        @kb.add("k")
        @kb.add("down")
        @kb.add("j")
        @kb.add("pageup")
        @kb.add("pagedown")
        @kb.add("home")
        @kb.add("end")
        def navigate(event):
            info = self.window.render_info
            page = info.window_height if info else rows
            offsets = {Keys.Up: -1, "k": -1, Keys.Down: 1, "j": 1,
                       Keys.PageUp: -page, Keys.PageDown: page, Keys.Home: -len(values), Keys.End: len(values)}
            self.move(offsets[event.key_sequence[-1].key])

        @kb.add("enter", eager=True)
        @kb.add("c-j", eager=True)
        def confirm(event):
            accept()

    def move(self, delta):
        self.index = min(len(self.values) - 1, max(0, self.index + delta))

    @property
    def current_value(self):
        return self.values[self.index][0]

    def is_focusable(self):
        return True

    def get_key_bindings(self):
        return self.keys

    def __pt_container__(self):
        return self.window

    def create_content(self, width, height):
        def line(i):
            key, label = self.values[i]
            cursor = i == self.index
            style = "class:dialog.selected" if cursor else ""
            prefix = "› " if cursor else "  "
            current = tr("当前") if self.default == key else ""
            detail = self.details.get(key, "")
            if self.default is not None:
                detail = (detail + "  " if detail and width >= 32 else "") + (current or " " * get_cwidth(tr("当前")))
            extra = min(get_cwidth(detail), max(0, width - (15 if self.default is not None else 17)))
            return [(style, _fit(prefix + label, width - extra)),
                    (style or ("class:dialog.current" if current else "class:dialog.hint"), _fit(detail, extra))]

        return UIContent(get_line=line, line_count=len(self.values),
                         cursor_position=Point(x=0, y=self.index), show_cursor=False)

    def mouse_handler(self, event):
        if event.event_type == MouseEventType.MOUSE_DOWN and event.button == MouseButton.LEFT:
            self.index = min(len(self.values) - 1, max(0, event.position.y))
        elif event.event_type in {MouseEventType.SCROLL_UP, MouseEventType.SCROLL_DOWN}:
            self.move(-1 if event.event_type == MouseEventType.SCROLL_UP else 1)
        else:
            return NotImplemented
        get_app().layout.focus(self.window)


class _DialogButtons:
    """Track one press across redraws, including releases outside the dialog."""
    pressed = previous = None

    def cancel(self):
        layout = get_app().layout
        if self.pressed is not None and layout.has_focus(self.pressed):
            layout.focus(self.previous)
        self.pressed = self.previous = None

    def dispatch(self, event, original):
        if event.event_type == MouseEventType.MOUSE_DOWN:
            self.cancel()
        try:
            return original(event)
        finally:
            if event.event_type == MouseEventType.MOUSE_UP:
                self.cancel()

    def button(self, text, handler):
        button = Button(text, handler=handler, width=max(8, get_cwidth(text) + 2), left_symbol="[", right_symbol="]")

        def mouse(event):
            if event.button != MouseButton.LEFT:
                return
            if event.event_type == MouseEventType.MOUSE_DOWN:
                self.previous = get_app().layout.current_window
                self.pressed = button
                get_app().layout.focus(button)
            elif (event.event_type == MouseEventType.MOUSE_UP and self.pressed is button
                  and get_app().layout.has_focus(button)):
                self.pressed = self.previous = None
                handler()

        button.control.mouse_handler = mouse
        return button


def dialog(title, body, buttons, *, help_text, info=None, width=64, compact_help="↑↓  Enter  Esc"):
    """Use the rows available to the terminal, keeping actions in view."""
    clicks = _DialogButtons()
    buttons = [clicks.button(label, handler) for label, handler in buttons]
    keys = KeyBindings()
    keys.add("tab")(focus_next)
    keys.add("s-tab")(focus_previous)
    if len(buttons) == 2:
        keys.add("right", filter=has_focus(buttons[0]))(focus_next)
        keys.add("left", filter=has_focus(buttons[1]))(focus_previous)

    def spacer():
        return ConditionalContainer(Window(height=1), Condition(lambda: get_app().output.get_size().rows >= 20))

    def shortcuts():
        room = min(width, get_app().output.get_size().columns) - 4
        if get_cwidth(help_text) <= room:
            return help_text
        if get_cwidth(compact_help) <= room:
            return compact_help
        return _fit("↑↓   Enter   Esc", max(0, room))

    rows = [spacer()]
    if info is not None:
        rows.append(Window(FormattedTextControl(info), height=Dimension(min=1, max=2),
                           dont_extend_height=True, wrap_lines=True))
    rows.extend([
        body, spacer(),
        Window(FormattedTextControl(shortcuts), height=1, style="class:dialog.hint"),
        VSplit(buttons, height=1, padding=2, align=HorizontalAlign.RIGHT),
    ])
    content = VSplit([Window(width=1), HSplit(rows), Window(width=1)])
    frame = Frame(body=content, title=title, style="class:dialog.body", modal=True,
                  width=Dimension(preferred=width, max=width), key_bindings=keys)
    frame.dispatch_mouse = clicks.dispatch
    return frame
