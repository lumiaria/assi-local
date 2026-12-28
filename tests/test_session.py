from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from assi import cli, interface_language as ui
from assi.messages import TEXT
from assi.ollama import LocalModel, Cancelled, Unavailable, conversation
from assi.session import Session


class Response(io.BytesIO):
    def __init__(self, value):
        self.status = 200
        super().__init__(value if isinstance(value, bytes) else json.dumps(value).encode())


class Transport:
    def __init__(self, *values):
        self.values = list(values)
        self.calls = []
        self.sock = None

    def request(self, method, path, body=None, headers=None):
        self.calls.append((method, path, json.loads(body) if body else {}))

    def getresponse(self):
        return Response(self.values.pop(0))

    def close(self):
        pass


MODELS = {"models": [{"name": "local:small"}, {"name": "local:large"}, {"name": "relay", "remote_host": "remote"},
                     {"name": "cloud:1"}, {"name": "has spaces"}, {"name": "local:large"}]}
INFO = {"capabilities": ["completion", "thinking"], "model_info": {"general.architecture": "a", "a.context_length": 90000}}


class Isolated(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": directory.name})
        env.start()
        self.addCleanup(env.stop)
        language = ui.session()
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)

    def invoke(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = cli.main(list(args))
        return code, buf.getvalue()


class Conversation(Isolated):
    def test_explicit_selection_stream_and_context(self):
        transport = Transport(MODELS, INFO,
            b'{"message":{"content":"An","thinking":"private"}}\n'
            b'{"message":{"content":"swer"},"done":true}\n')
        with patch("http.client.HTTPConnection", return_value=transport) as connection:
            session = Session()
            session.history = [("a", "b")]
            session.handle("/model 2")
            self.assertEqual("local:large", session.preferred)
            self.assertEqual([], session.history)
            self.assertEqual("local:large", Session().preferred)
            pieces = []
            self.assertEqual("Answer", session.chat("Question", pieces.append))
            self.assertEqual(pieces, ["An", "swer"])
            self.assertEqual(session.history, [("Question", "Answer")])
            self.assertEqual([x.args[:2] for x in connection.call_args_list], [("127.0.0.1", 11434)] * 3)
            self.assertEqual([x[1] for x in transport.calls], ["/api/tags", "/api/show", "/api/chat"])
            body = transport.calls[-1][2]
            self.assertFalse(body["think"])
            self.assertEqual(body["options"]["num_ctx"], 16384)
            self.assertNotIn("tools", body)

    def test_model_list_hides_remote_rows(self):
        with patch("http.client.HTTPConnection", return_value=Transport(MODELS)):
            self.assertEqual(LocalModel().models(), ["local:small", "local:large"])

    def test_declines_remote_embedding_only_and_tiny_models(self):
        for info in ({"remote_model": "remote"}, {"capabilities": ["embedding"]},
                     {"model_info": {"general.architecture": "a", "a.context_length": 512}}):
            provider = Transport(MODELS, info)
            with patch("http.client.HTTPConnection", return_value=provider):
                session = Session()
                with self.assertRaises(Unavailable):
                    session.handle("/model 1")
                self.assertEqual(session.model.name, "")
                self.assertEqual(list(self.root.iterdir()), [])
                self.assertEqual(len(provider.calls), 2)

    def test_no_prompt_on_missing_choice(self):
        transport = Transport(MODELS)
        with patch("http.client.HTTPConnection", return_value=transport):
            with self.assertRaises(Unavailable):
                Session(preferred="absent").chat("question")
        self.assertEqual(len(transport.calls), 1)

    def test_failed_streams_never_commit_context(self):
        for reply in (
            b'{"message":{"content":"unfinished"}}\n', b'bad',
            b'{"message":{"content":"a"},"done":true,"done_reason":"length"}\n',
            b'{"message":{"tool_calls":[{}]},"done":true}',
            b'{"message":{"content":"a"},"remote_model":"other","done":true}',
        ):
            with patch("http.client.HTTPConnection", return_value=Transport(MODELS, INFO, reply)):
                session = Session()
                with self.assertRaises(Unavailable):
                    session.handle("Explain a pendulum")
                self.assertEqual(session.history, [])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_cancel_before_and_during_stream(self):
        session = Session()
        session.cancel()
        with self.assertRaises(Cancelled):
            session.chat("one")
        session.begin()
        with patch("http.client.HTTPConnection", return_value=Transport(
                MODELS, INFO, b'{"message":{"content":"a"},"done":true}')):
            with self.assertRaises(Cancelled):
                session.chat("two", lambda chunk: session.cancel())
            self.assertEqual(session.history, [])
        self.assertIsNone(session.model._active)

    def test_history_keeps_whole_turns(self):
        history = [("X" * 1900, "A"), ("short", "B")]
        self.assertEqual([m["content"] for m in conversation(history, "C", 4096)], ["short", "B", "C"])
        with self.assertRaises(ValueError):
            conversation([], "W" * 2000, 4096)

    def test_does_not_run_output_as_commands(self):
        transport = Transport(MODELS, INFO, b'{"message":{"content":"/language de"},"done":true}')
        with patch("http.client.HTTPConnection", return_value=transport):
            code, answer = self.invoke("--ask", "/language zh")
            self.assertEqual((code, answer.strip()), (0, "/language de"))
        self.assertEqual(transport.calls[-1][2]["messages"][-1]["content"], "/language zh")
        self.assertEqual(list(self.root.iterdir()), [])


class Languages(Isolated):
    def test_first_boot_then_language_and_theme_persist(self):
        self.assertEqual(ui.language(), "en")
        self.assertEqual(list(self.root.iterdir()), [])
        session = Session()
        session.history.append(("text", "reply"))
        with patch("http.client.HTTPConnection", side_effect=AssertionError):
            for phrase, target in [("请把界面改成中文", "zh"), ("Bitte auf Deutsch umstellen.", "de"),
                                   ("Switch the interface to English", "en"), ("/language zh", "zh")]:
                session.handle(phrase)
                self.assertEqual((ui.language(), ui.stored()), (target, target))
            self.assertEqual(session.history, [("text", "reply")])
            session.handle("/theme paper")
            self.assertEqual(Session().settings.colors, "paper")
        self.assertEqual(ui.config_path().relative_to(self.root).as_posix(), "assi-local/language.json")
        for path in self.root.rglob("*.json"):
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertNotIn("reply", path.read_text())

    def test_negative_embedded_and_multiline_examples(self):
        for phrase in ("Don't switch to German", "请用德语回答这个问题", "不要把界面换成英文",
                       "Explain “switch to English”", "Auf Deutsch antworten", "/cards change to German",
                       "Read this\nswitch to English", " /language de\nquoted text"):
            self.assertIsNone(ui.request(phrase), phrase)
        self.assertIsNone(ui.request("切换到德语", attachments=("file",)))

    def test_malformed_and_linked_config_remains_safe(self):
        path = ui.config_path()
        path.parent.mkdir()
        target = self.root / "example"
        target.write_text("unchanged")
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            ui.change("de")
        self.assertEqual(target.read_text(), "unchanged")
        path.unlink()
        for invalid in ("[]", '{"language":"bad"}', "!" * 2000, "{}"):
            path.write_text(invalid)
            self.assertEqual(ui.stored(), "en")

    def test_no_change_on_write_error(self):
        with patch("assi.settings.atomic", side_effect=OSError):
            with self.assertRaises(OSError):
                ui.change("de")
        self.assertEqual(ui.language(), "en")

    def test_dictionary_placeholders_and_commands(self):
        from string import Formatter
        def placeholders(text):
            return sorted(field for _, field, _, _ in Formatter().parse(text) if field is not None)
        for key, translations in TEXT.items():
            self.assertEqual(len(translations), 2)
            for value in translations:
                self.assertEqual(placeholders(key), placeholders(value), key)
                self.assertTrue(value.strip())
        for lang in ui.LANGUAGES:
            with ui.session(lang):
                text = Session().handle("/help")
                for name in ("/language", "/cards", "/new", "/models", "/quit"):
                    self.assertIn(name, text)

    def test_config_language_no_contact_and_isolated_template(self):
        with patch("http.client.HTTPConnection", side_effect=AssertionError):
            self.assertEqual(self.invoke("--language", "de")[0], 0)
            self.assertIn("Deutsch", self.invoke("--language")[1])
            self.assertEqual(self.invoke("--language", "zz")[0], 1)
            code, out = self.invoke("--privacy", "template")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["format"], "assi.memory")

    def test_bad_path_does_not_contact_model(self):
        with patch("http.client.HTTPConnection", side_effect=AssertionError):
            self.assertEqual(self.invoke("--cards", str(self.root / "absent.txt"))[0], 1)


if __name__ == "__main__":
    unittest.main()
