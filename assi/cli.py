"""Terminal and noninteractive entry points for the public edition."""
from __future__ import annotations

import argparse
import sys

from . import APP_TITLE, cards, interface_language as ui
from .interface_language import tr
from .ollama import Cancelled, Unavailable, clean
from .session import Session


def parser():
    p = argparse.ArgumentParser(
        prog="assi-local", allow_abbrev=False,
        description=tr("与本机 Ollama 对话，或生成可回查原文的三语学习草稿。"),
        epilog=tr("内存中的对话和卡片随会话结束而清除。输入 /help 查看操作。"),
    )
    p.add_argument("--version", action="version", version=APP_TITLE)
    p.add_argument("--model", metavar="NAME", default="", help=tr("本次使用指定的本地模型"))
    action = p.add_mutually_exclusive_group()
    action.add_argument("--ask", metavar="TEXT", help=tr("提问一次，输出纯文本"))
    action.add_argument("--models", action="store_true", help=tr("查看可用的本地模型"))
    action.add_argument("--language", nargs="?", const="", metavar="en|zh|de", help=tr("查看或选择界面语言"))
    action.add_argument("--theme", choices=("bauhaus", "paper", "forest"), help=tr("选择配色"))
    action.add_argument("--cards", metavar="FILE", help=tr("从 UTF-8 的 .txt 或 .md 文件生成草稿"))
    action.add_argument("--plain", action="store_true", help=tr("在终端使用逐行对话"))
    action.add_argument("--privacy", nargs=argparse.REMAINDER, help=tr("空白记忆结构和本地脱敏工具"))
    p.add_argument("--output", metavar="FILE.tsv", help=tr("与 --cards 合用，另存到新的 TSV 文件"))
    return p


def message(error):
    if isinstance(error, (KeyboardInterrupt, Cancelled)):
        return tr("已停止")
    if isinstance(error, (OSError, UnicodeError)):
        return tr("无法访问文件，请检查路径、权限和编码。")
    return clean(error) if isinstance(error, (ValueError, Unavailable)) else tr("任务未完成，请重试。")


def plain(session):
    from prompt_toolkit import PromptSession

    editor = PromptSession()
    print(APP_TITLE + "   /help   /quit")
    while True:
        try:
            text = editor.prompt("› ").strip()
        except EOFError:
            return 0
        except KeyboardInterrupt:
            continue
        if text == "/quit":
            return 0
        if not text:
            continue
        try:
            session.begin()
            print(clean(session.handle(text)))
        except (KeyboardInterrupt, Cancelled):
            session.cancel()
            print(tr("已停止"))
        except (OSError, ValueError, Unavailable) as error:
            print(message(error), file=sys.stderr)


def run(argv):
    p = parser()
    args = p.parse_args(argv)
    if args.output is not None and not args.cards:
        p.error(tr("--output 必须与 --cards 一起使用"))
    if args.privacy is not None:
        from . import memory_privacy
        return memory_privacy.main(args.privacy)
    if args.language is not None:
        print(ui.change(args.language))
        return 0
    session = Session(args.model)
    session.begin()
    try:
        if args.theme:
            result = session.handle("/theme " + args.theme)
        elif args.models:
            result = session.handle("/models")
        elif args.cards is not None:
            result = session.study(cards.read_source(args.cards))
            if args.output is not None:
                result += "\n\n" + cards.export(session.drafts(), args.output)
        elif args.ask is not None:
            if not args.ask.strip():
                raise ValueError(tr("请输入问题"))
            # Never interpret a noninteractive question as an application command.
            result = session.chat(args.ask)
        elif not (sys.stdin.isatty() and sys.stdout.isatty()):
            p.print_help()
            return 0
        elif args.plain:
            return plain(session)
        else:
            from .tui import Terminal
            return Terminal(session).run()
        print(clean(result))
        return 0
    except (KeyboardInterrupt, Cancelled):
        session.cancel()
        raise


def main(argv=None):
    try:
        with ui.session():
            try:
                return run(sys.argv[1:] if argv is None else argv)
            except (OSError, ValueError, Unavailable, KeyboardInterrupt, Cancelled) as error:
                if isinstance(error, BrokenPipeError):
                    return 1
                print(message(error), file=sys.stderr)
                return 130 if isinstance(error, (KeyboardInterrupt, Cancelled)) else 1
    except BrokenPipeError:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
