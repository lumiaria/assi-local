"""Measure and route clicks in terminal cells, independent of the terminal font."""
from prompt_toolkit.formatted_text import fragment_list_width
from prompt_toolkit.mouse_events import MouseButton, MouseEventType
from prompt_toolkit.utils import get_cwidth


def fit(value: str, width: int) -> str:
    """Shorten one display line without splitting a double-width character."""
    if width < 1:
        return ""
    text = " ".join(value.split())
    if get_cwidth(text) <= width:
        return text
    used = 0
    for i, char in enumerate(text):
        used += get_cwidth(char)
        if used >= width:
            return text[:i].rstrip() + "…"
    return text


def gap(left, right, width):
    """Align groups of styled and clickable fragments on a single row."""
    space = width - fragment_list_width(left) - fragment_list_width(right)
    return left + [("", " " * max(space, 0))] + right


class TerminalView:
    def __init__(self, ui):
        self.ui = ui
        self.pressed = None

    @property
    def width(self):
        return self.ui.app.output.get_size().columns

    def click(self, action, *, target=None):
        # A redraw can replace the fragment handlers between press and release.
        # A release alone (e.g. dragging out of the editor) never triggers an action.
        key = (getattr(action, "__code__", action), target)
        def handle(event):
            if self.ui.modal or event.button != MouseButton.LEFT:
                return
            if event.event_type == MouseEventType.MOUSE_DOWN:
                self.pressed = (key, self.ui.input.text)
            elif event.event_type == MouseEventType.MOUSE_UP:
                pressed, self.pressed = self.pressed, None
                if pressed == (key, self.ui.input.text):
                    action()
        return handle
