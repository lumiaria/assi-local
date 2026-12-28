"""Local, per-window UI language. This never translates prompts or changes permissions."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import unicodedata

DEFAULT = "en"
LANGUAGES = {"en": "English", "zh": "简体中文", "de": "Deutsch"}
_active = DEFAULT
_NAMES = {
    "en": "en|en-us|en-gb|english|englisch|英语|英文|美式英语|英式英语",
    "zh": "zh|zh-cn|zh-hans|中文|简体中文|简体|汉语|chinese|simplified chinese|chinesisch|vereinfachtes chinesisch",
    "de": "de|de-de|deutsch|german|德语|德文",
}
_ALIAS = {name: key for key, names in _NAMES.items() for name in names.split("|")}
_NAME = "(?P<language>" + "|".join(re.escape(s) for s in sorted(_ALIAS, key=len, reverse=True)) + ")"
_UI = r"(?:(?:the |my |your )?(?:(?:assi |app |display |ui |interface |menu )?language|app|interface|ui|menus?))"
_DE_UI = r"(?:(?:die |meine |deine |der )?(?:benutzeroberfläche|oberfläche|sprache|anzeigesprache|menüsprache|ui))"
_ZH_UI = r"(?:(?:assi|你的|你)?(?:的)?(?:界面|系统|显示|菜单|应用|助手)?(?:语言)?)"
_PATTERNS = tuple(re.compile(template.replace("<name>", _NAME)) for template in (
    rf"(?:我想(?:要)?|麻烦|能不能|能否|请|帮我|给我|可以){{0,3}}(?:将|把|让)?{_ZH_UI}"
    r"(?:切换|改|更改|换|调|设置|设定|设|切)(?:一下)?(?:界面|显示)?(?:语言)?(?:成|到|为|至|回)?<name>(?:版|界面)?(?:吗|吧|谢谢)?",
    r"(?:我想|请|帮我)?(?:使用|用|显示|启用)<name>(?:版)?(?:界面|菜单)(?:吧|谢谢)?",
    rf"(?:(?:can|could|would) you )?(?:please )?(?:switch|change|set|turn) (?:{_UI} )?(?:(?:over|back) )?(?:to|into) <name>(?:,? please)?",
    rf"(?:please )?(?:use|show|display) (?:{_UI} in <name>)(?:,? please)?",
    r"(?:please )?(?:use|switch to) (?:the )?<name> (?:interface|ui|menus?)(?:,? please)?",
    rf"(?:bitte )?(?:stell(?:e|en sie)?|wechsel(?:e|n sie)?|wechsle|schalt(?:e|en sie)?|setz(?:e|en sie)?|änder(?:e|n sie)?) "
    rf"(?:{_DE_UI} )?(?:bitte )?(?:wieder )?(?:auf|zu) <name>(?: um| ein)?(?: bitte)?",
    rf"(?:(?:kannst|könntest) du )?(?:bitte )?(?:{_DE_UI} )?(?:bitte )?(?:wieder )?(?:auf|zu) <name> (?:umstellen|wechseln|einstellen|ändern|umschalten)(?: bitte)?",
    rf"(?:bitte )?{_DE_UI} (?:bitte )?(?:wieder )?auf <name>",
    rf"(?:bitte )?(?:zu|auf) <name> wechseln",
    r"(?:please )?(?:switch|change) (?:back )?to (?:the )?<name> (?:interface|ui)",
    rf"(?:bitte )?{_DE_UI} (?:zu|in) <name> (?:anzeigen|ändern)",
))


def config_path():
    root = os.environ.get("XDG_CONFIG_HOME")
    directory = Path(root) if root and Path(root).is_absolute() else Path.home() / ".config"
    return directory / "assi-local" / "language.json"


def stored():
    path = config_path()
    try:
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 1024:
            value = json.loads(path.read_bytes())
            code = value.get("language") if isinstance(value, dict) else None
            if isinstance(code, str) and code in LANGUAGES:
                return code
    except (OSError, ValueError, RecursionError):
        pass
    return DEFAULT


def language():
    return _active


@contextmanager
def session(code=None):
    """The CLI owns the process. A library caller can also opt into a locale."""
    global _active
    previous = _active
    if code is not None and code not in LANGUAGES:
        raise ValueError("en | zh | de")
    _active = code or stored()
    try:
        yield
    finally:
        _active = previous


def tr(key, *values):
    """Only call with UI constants, including format fields. User data is never a key."""
    result = key
    if _active != "zh":
        from .messages import TEXT
        pair = TEXT.get(key)
        if pair:
            result = pair[_active == "de"]
    return result.format(*values) if values else result


def code_for(value):
    return _ALIAS.get(unicodedata.normalize("NFKC", value).strip().lower())


def request(text, attachments=()):
    """None is ordinary text, '' shows choices, other strings must validate on save."""
    if not isinstance(text, str) or not text or len(text) > 140 or len(text.splitlines()) != 1:
        return None
    words = text.strip().split(maxsplit=1)
    if not words:
        return None
    if words[0] in {"/language", "/lang"}:
        return words[1] if len(words) == 2 else ""
    if attachments:
        return None
    message = " ".join(unicodedata.normalize("NFKC", text).strip().lower().split()).rstrip(".。!?")
    if message in ("界面语言", "切换语言", "切换界面语言", "interface language",
                   "switch language", "change language", "sprache wechseln", "sprache ändern"):
        return ""
    if re.search(r"[\u3400-\u9fff]", message):
        message = re.sub(r"(?<=[\u3400-\u9fff]) +| +(?=[\u3400-\u9fff])", "", message)
    for pattern in _PATTERNS:
        match = pattern.fullmatch(message)
        if match:
            return _ALIAS[match["language"]]
    return None


def change(value):
    global _active
    if not value.strip():
        return tr("界面语言 · {0}", LANGUAGES[_active]) + "\n/language en · English    /language zh · 简体中文    /language de · Deutsch"
    code = code_for(value)
    if code is None:
        raise ValueError(tr("支持的界面语言为英语、简体中文和德语。请使用 /language en|zh|de"))
    from .settings import atomic
    path = config_path()
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError(tr("无法安全保存界面语言，已保留原设置。"))
    atomic(path, {"language": code})
    if stored() != code:
        raise OSError(tr("保存界面语言后无法确认，已保留本窗口原设置。"))
    _active = code
    return tr("界面已切换为简体中文。下次启动仍使用此语言。")
