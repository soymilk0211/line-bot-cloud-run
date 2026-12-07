"""雙語支援：語言檔載入、語言偵測、指令辨識、使用者語言偏好。

新增語言：在 locales/ 放 <代碼>.json（key 需與 zh_TW.json 完全一致），
並把代碼加進 LANGS。"""
import json
import os
import re
from pathlib import Path

LOCALE_DIR = Path(__file__).parent / "locales"
LANGS = ("zh_TW", "en")
_CJK = re.compile(r"[㐀-鿿]")
_LATIN = re.compile(r"[A-Za-z]")
_TRAIL = re.compile(r"[\s.,!?;:。，！？；：~～…]+$")
_LEAD = re.compile(r"^(?:please|pls|plz|請|麻煩)\s*", re.I)

_locales = {c: json.loads((LOCALE_DIR / f"{c}.json").read_text("utf-8")) for c in LANGS}
# 使用者偏好（記憶體；shortcut: 多實例/重啟會遺失，正式請改 Firestore/Redis）
_prefs: dict[str, str] = {}
_PREFS_MAX = 100_000


def default_lang() -> str:
    v = os.getenv("DEFAULT_LANG", "zh_TW")
    return v if v in LANGS else "zh_TW"


def auto_detect_enabled() -> bool:
    return os.getenv("AUTO_DETECT_LANG", "true").strip().lower() not in ("0", "false", "no", "off")


def t(key: str, lang: str | None = None) -> str:
    """取文案；缺 key 退回預設語言，再缺就回 key 本身，不丟錯。"""
    for code in (lang, default_lang()):
        if code in _locales and key in _locales[code]:
            return _locales[code][key]
    return key


def detect_lang(text: str) -> str | None:
    """含中文字→zh_TW；純英文字母→en；其餘（空字串、emoji、數字）→None。"""
    if _CJK.search(text):
        return "zh_TW"
    return "en" if _LATIN.search(text) else None


def _norm(text: str) -> str:
    s = _TRAIL.sub("", " ".join(text.lower().split()))
    return " ".join(_LEAD.sub("", s).split())


_ALIASES = {}
for _code in LANGS:
    for _k, _v in _locales[_code].items():
        if _k.startswith("alias."):
            for _a in _v:
                _ALIASES[_norm(_a)] = _k[6:]


def match_intent(text: str) -> str | None:
    """整句比對（不是子字串），所以一般聊天句子不會誤判。"""
    intent = _ALIASES.get(_norm(text))
    if intent and intent.startswith("lang_") and not auto_detect_enabled():
        return None  # 固定單一語言時，不開放切換
    return intent


def resolve_lang(user_id: str | None, text: str, intent: str | None = None) -> str:
    """決定回覆語言並記住偏好。"""
    if not auto_detect_enabled():
        return default_lang()
    if intent and intent.startswith("lang_"):
        lang = intent[5:]
    else:
        lang = detect_lang(text) or _prefs.get(user_id or "") or default_lang()
    if user_id:
        if user_id not in _prefs and len(_prefs) >= _PREFS_MAX:
            _prefs.pop(next(iter(_prefs)))  # 滿了就丟最舊的，避免記憶體無限成長
        _prefs[user_id] = lang
    return lang


def quick_reply(lang: str) -> dict:
    """LINE Quick Reply：點了會送出該語言的指令文字。"""
    items = [("btn.hours", "cmd.hours", lang), ("btn.help", "cmd.help", lang)]
    if auto_detect_enabled():
        items.append(("btn.lang", "cmd.lang", lang))
    return {"items": [
        {"type": "action", "action": {"type": "message", "label": t(b, lang)[:20], "text": t(c, lang)}}
        for b, c, lang in items
    ]}
