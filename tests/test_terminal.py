from __future__ import annotations

import asyncio
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from prompt_toolkit.data_structures import Size
from prompt_toolkit.formatted_text import fragment_list_width
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from assi import interface_language as ui
from assi.home_view import rows
from assi.session import Session
from assi.tui import Terminal


class Keyboard(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": directory.name})
        env.start()
        self.addCleanup(env.stop)
        lang = ui.session()
        lang.__enter__()
        self.addCleanup(lang.__exit__, None, None, None)
        context = create_pipe_input()
        self.pipe = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.session = Session()
        self.output = DummyOutput()
        self.terminal = Terminal(self.session, input=self.pipe, output=self.output)
        self.app = self.terminal.app
        self.task = asyncio.create_task(self.app.run_async(set_exception_handler=False))
        await self.until(lambda: self.app.is_running and self.app.renderer.last_rendered_screen)

    async def asyncTearDown(self):
        self.session.cancel()
        if self.app.is_running and not self.app.is_done:
            self.app.exit(result=0)
        await asyncio.wait_for(self.task, 3)

    async def until(self, condition, timeout=3):
        async def watch():
            while not condition():
                if self.task.done():
                    self.task.result()
                    self.fail("Application exited early")
                await asyncio.sleep(.01)
        await asyncio.wait_for(watch(), timeout)

    async def send(self, value, condition):
        self.pipe.send_text(value)
        await self.until(condition)

    async def test_language_keeps_draft(self):
        t = self.terminal
        await self.send("sample", lambda: t.input.text == "sample")
        await self.send("\x1b[20~", lambda: t.modal == "language")
        await self.send("\x1b[B\r", lambda: ui.language() == "zh")
        self.assertEqual(t.input.text, "sample")
        self.assertEqual(ui.stored(), "zh")
        await self.send("\x1b[20~", lambda: t.modal == "language")
        await self.send("\x1b[B\x1b", lambda: not t.modal)
        self.assertEqual(ui.language(), "zh")
        self.assertEqual(t.input.text, "sample")

    async def test_menu_stages_only_and_preserves_input(self):
        t = self.terminal
        with patch.object(t.session, "handle", side_effect=AssertionError):
            await self.send("\x1b[18~", lambda: t.modal == "actions")
            await self.send("/model \r", lambda: not t.modal)
            self.assertTrue(t.input.text.startswith("/model"))
            current = t.input.text
            await self.send("\x1b[18~", lambda: t.modal == "actions")
            await self.send("\r", lambda: bool(t.notice))
            self.assertEqual(t.input.text, current)
            await self.send("\x1b", lambda: not t.modal)
            self.assertEqual(t.input.text, current)

    async def test_paste_is_one_draft(self):
        t = self.terminal
        text = "/language zh\n/quit"
        await self.send("\x1b[200~" + text + "\x1b[201~", lambda: t.input.text == text)
        self.assertEqual(ui.language(), "en")
        self.assertFalse(t.output.text)
        await self.send("\x03", lambda: not t.input.text)
        await self.send("a\x1b\rb", lambda: t.input.text == "a\nb")

    async def test_interface_change_is_local_and_reversible(self):
        t = self.terminal
        await self.send("把界面改成中文\r", lambda: ui.language() == "zh" and not t.busy)
        await self.send("Bitte auf Deutsch umstellen\r", lambda: ui.language() == "de" and not t.busy)
        await self.send("Switch the interface to English\r", lambda: ui.language() == "en" and not t.busy)
        await self.send("/theme paper\r", lambda: t.session.settings.colors == "paper" and not t.busy)
        self.assertFalse(t.output.text)
        self.assertFalse(t.session.history)

    async def test_cancel_during_stream_does_not_replace_new_input(self):
        t = self.terminal
        started = threading.Event()
        t.session.model.name = "local"
        t.session.model.ctx = 4096

        def generate(messages, *, write):
            write("partial")
            started.set()
            t.session.model.stopped.wait(3)
            t.session.model.check()
            return "finished"

        with patch.object(t.session.model, "generate", side_effect=generate):
            await self.send("question\r", started.is_set)
            await self.send("next", lambda: t.input.text == "next")
            await self.send("\x1b", lambda: not t.busy)
        self.assertEqual(t.input.text, "next")
        self.assertEqual(t.session.history, [])
        self.assertEqual(t.output.text, "")

    async def test_responsive_greeting(self):
        t = self.terminal
        for code in ui.LANGUAGES:
            with ui.session(code):
                for w, h in ((24, 8), (31, 16), (44, 13), (55, 10), (64, 17), (80, 19), (100, 25)):
                    self.output.get_size = lambda: Size(rows=h, columns=w)
                    lines = rows(t.view, w, h)
                    self.assertLessEqual(len(lines), h)
                    for line in [*lines, t.header(), t.footer()]:
                        self.assertLessEqual(fragment_list_width(line), w, (w, h, line))

    async def test_unknown_command_has_no_side_effects(self):
        t = self.terminal
        await self.send("/unknown\r", lambda: t.notice and not t.busy)
        self.assertEqual(t.input.text, "/unknown")
        self.assertEqual(t.output.text, "")
        self.assertEqual(t.session.history, [])


if __name__ == "__main__":
    unittest.main()
