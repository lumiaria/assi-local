"""Synthetic material and model. No private inputs, local service or Anki required."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from assi import cards
from assi.ollama import Cancelled, Unavailable
from assi.session import Session


def example():
    return {
        "question": {"en": "What is the unit of length?", "de": "Was ist die Längeneinheit?", "zh": "长度单位是什么？"},
        "answer": {"en": "metre", "de": "Meter", "zh": "米"},
        "quote": "The SI unit of length is the metre.",
    }


class Model:
    name = "sample"
    ctx = 8192
    thinking = False

    def __init__(self, response=None):
        self.payload = response or {"cards": [example()]}
        self.requests = []

    def begin(self):
        pass

    def check(self):
        pass

    def generate(self, messages, **options):
        self.requests.append((messages, options))
        return json.dumps(self.payload)


class Cards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict("os.environ", {"XDG_CONFIG_HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.quote = example()["quote"]

    def test_exact_quote_all_languages_and_line_number(self):
        model = Model()
        source = "Title\n\n" + self.quote + "\n"
        batch = cards.generate(model, source)
        self.assertEqual(len(batch.cards), 1)
        self.assertEqual(batch.cards[0].line, 3)
        self.assertEqual(batch.cards[0].question[1], example()["question"]["de"])
        self.assertEqual(model.requests[0][0][-1]["content"], source)
        self.assertEqual(model.requests[0][1]["schema"], cards.FORMAT)
        self.assertIn(self.quote, cards.review(batch))

    def test_incomplete_copied_and_unattributed_answers_are_rejected(self):
        bad = example()
        del bad["answer"]["de"]
        rows = [bad, dict(example(), quote="Invented evidence"),
                dict(example(), answer=example()["question"]), False, {"quote": "text"}]
        found = cards.generate(Model({"cards": rows}), self.quote)
        self.assertEqual(found.rejected, 5)
        self.assertEqual(found.empty, 1)
        self.assertFalse(found.cards)

    def test_quotes_must_belong_to_the_correct_window(self):
        batch = cards.generate(Model(), self.quote + "word " * 3900)
        self.assertGreater(batch.sections, 2)
        self.assertEqual(batch.rejected, batch.sections - 1)
        self.assertEqual(len(batch.cards), 1)

    def test_normalized_question_uniqueness(self):
        duplicate = example()
        duplicate["question"] = {"en": "Other?", "de": "WAS IST DIE LÄNGENEINHEIT?", "zh": "长度是什么？"}
        batch = cards.generate(Model({"cards": [example(), duplicate]}), self.quote)
        self.assertEqual((len(batch.cards), batch.duplicates), (1, 1))

    def test_all_utf8_characters_covered_in_order(self):
        for size in (512, 848, 6800):
            source = ("电路. Strom! 😄\n德语ß不分割。\n\n" * 250) + "终"
            last = 0
            for offset, window in cards.sections(source, size):
                self.assertLessEqual(len(window.encode()), size)
                self.assertEqual(window, source[offset:offset+len(window)])
                self.assertLessEqual(offset, last)
                self.assertGreater(offset + len(window), last)
                last = offset + len(window)
            self.assertEqual(last, len(source))

    def test_each_call_has_its_own_input(self):
        model = Model()
        session = Session(model=model)
        session.history.append(("previous", "not in study material"))
        session.handle("/cards " + self.quote)
        messages, opts = model.requests[0]
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertEqual(len(session.history), 1)
        self.assertNotIn("previous", json.dumps(messages))
        self.assertIn("cards", opts["schema"]["properties"])
        session.handle("/new")
        self.assertFalse(session.history)
        self.assertIsNone(session.batch)

    def test_no_replace_on_zero_cards_bad_output_or_cancellation(self):
        model = Model()
        session = Session(model=model)
        session.study(self.quote)
        initial = session.batch
        for failure in ("{}", "null", '{"cards":[null]}', '{"cards":[]}', "[", Cancelled(), Unavailable()):
            with patch.object(model, "generate", side_effect=[failure]):
                with self.assertRaises((ValueError, Cancelled, Unavailable)):
                    session.study(self.quote)
                self.assertIs(session.batch, initial)

    def test_no_partial_results_after_late_interruption(self):
        session = Session(model=Model())
        with patch.object(session.model, "generate", side_effect=[json.dumps({"cards": [example()]}), Cancelled()]):
            with self.assertRaises(Cancelled):
                session.study(self.quote + " letter" * 1600)
        self.assertIsNone(session.batch)

    def test_quoted_path_utf8_bom_and_space(self):
        source = self.root / "sample source.md"
        source.write_bytes(b"\xef\xbb\xbf# title\r\n" + self.quote.encode())
        self.assertTrue(cards.read_source(source).startswith("# title\n"))
        session = Session(model=Model())
        session.handle(f'/cards @"{source}"')
        self.assertEqual(session.drafts().cards[0].line, 2)
        self.assertIn(self.quote, session.handle("/drafts"))
        target = self.root / "export 1.tsv"
        session.handle(f"/export {target}")
        self.assertIn(self.quote, target.read_text())

    def test_unsupported_path_encoding_limit_and_symlink(self):
        for name, value in [("source.csv", b"CSV"), ("note.md", b"\xff"), ("large.txt", b"1"*(cards.MAX_BYTES+1))]:
            path = self.root / name
            path.write_bytes(value)
            with self.assertRaises(ValueError):
                cards.read_source(path)
        link = self.root / "link.md"
        link.symlink_to(path)
        with self.assertRaises(ValueError):
            cards.read_source(link)

    def test_anki_tsv_layout_and_html_escaping(self):
        item = example()
        item["answer"]["de"] = '<b>m</b> & "length"'
        item["question"]["zh"] += "\t\n单位"
        batch = cards.generate(Model({"cards": [item]}), self.quote)
        target = self.root / "out.tsv"
        cards.export(batch, target)
        rows = target.read_text().splitlines()
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0:3], ["#separator:tab", "#html:true", "#columns:Front\tBack"])
        front, back = rows[3].split("\t")
        for code in cards.LANGS:
            self.assertIn(f'lang="{code}"', front)
            self.assertIn(f'lang="{code}"', back)
        self.assertIn("&lt;b&gt;m&lt;/b&gt;", back)
        self.assertEqual(target.stat().st_mode & 0o077, 0)
        self.assertIn(self.quote, back)

    def test_export_cannot_overwrite_or_follow_link(self):
        batch = cards.generate(Model(), self.quote)
        path = self.root / "file.tsv"
        path.write_text("unchanged")
        link = self.root / "link.tsv"
        link.symlink_to(path)
        for dest in (path, link, self.root / "x.csv"):
            with self.assertRaises(ValueError):
                cards.export(batch, dest)
        self.assertEqual(path.read_text(), "unchanged")
        self.assertEqual(len(list(self.root.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
