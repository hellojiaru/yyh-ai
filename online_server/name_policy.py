# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""Deterministic Player Nicknames & Open-Source Room Name Content Policy.

Design goals (Zero-PII, Zero-Moderation-Overhead):
  1. Player nicknames are 100% server-derived from each player's Ed25519 player_id
     using a 32 x 32 Yu Yu Hakusho themed lexicon + 4-hex identity suffix
     (e.g. `炎杀·斗神#A0A8`). Clients cannot inject custom ads or insults.
  2. Custom room names are validated against:
       - Clean length & printable character bounds (2..20 chars)
       - Anti-URL / anti-contact / anti-long-digit spam regexes
       - MIT-licensed open-source CN/EN wordlists (konsheng/Sensitive-lexicon +
         snguyenthanh/better_profanity) via a fast zero-dependency DFA Trie +
         ASCII word-boundary matcher, with a Yu Yu Hakusho fighting-game whitelist.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

WORDLISTS_DIR = Path(__file__).resolve().parent / "wordlists"
CN_WORDLIST_PATH = WORDLISTS_DIR / "cn_sensitive_mit.txt"
EN_WORDLIST_PATH = WORDLISTS_DIR / "en_profanity_mit.txt"

# 32 x 32 = 1,024 Yu Yu Hakusho themed random-combo player titles
NICK_PREFIXES: tuple[str, ...] = (
    "灵界", "魔界", "暗黑", "灵光", "炎杀", "妖狐", "次元", "修罗",
    "疾风", "雷禅", "圣光", "黑龙", "蔷薇", "百裂", "冥界", "天界",
    "幻海", "冻矢", "阵风", "赤焰", "幽蓝", "苍穹", "绯红", "星陨",
    "破邪", "无双", "鬼神", "霜华", "紫电", "烈阳", "夜叉", "天狼",
)

NICK_SUFFIXES: tuple[str, ...] = (
    "灵侦探", "拳圣", "剑豪", "斗神", "武者", "枪手", "游侠", "行者",
    "宗师", "战魂", "先驱", "狂徒", "孤狼", "行客", "使者", "破军",
    "猎手", "影武", "天骄", "霸者", "新星", "奇侠", "猛士", "幻影",
    "雷鸣", "烈风", "炽炎", "冰刃", "魔将", "灵师", "侠客", "决斗家",
)

# Extra high-signal CN ad/spam phrases always blocked in room names
EXTRA_CN_AD_TERMS: tuple[str, ...] = (
    "加微信", "加微", "加群", "微信群", "扣扣群", "企鹅群", "扫码加",
    "代练", "外挂", "开挂", "刷分", "卖号", "收号", "招代理", "兼职日结",
    "博彩", "赌博", "棋牌", "裸聊", "约炮", "翻墙", "梯子", "科学上网",
    "私聊加", "便宜出", "低价出", "免费领", "返利", "刷单", "菠菜",
)

# Whitelisted gaming/YYH words so open-source lexicons never false-positive normal rooms
SAFE_GAME_TERMS: frozenset[str] = frozenset({
    "幽游", "白书", "魔强", "统一战", "浦饭", "幽助", "桑原", "藏马", "飞影", "幻海", "仙水",
    "户愚吕", "户愚吕弟", "户愚吕兄", "灵丸", "灵光", "炎杀", "黑龙", "黑龙波", "魔界", "灵界",
    "暗黑", "暗黑武术会", "魔界统一战", "武术", "武术会", "切磋", "单挑", "乱斗", "练习", "新手",
    "萌新", "高手", "组队", "好友", "原版", "日版", "天梯", "排位", "陪练", "对决", "擂台", "开黑",
    "观战", "房间", "欢迎", "来战", "连招", "反击", "爆发", "必杀", "超必杀", "人界", "妖狐",
    "蔷薇", "次元", "次元刀", "修罗", "雷禅", "黄泉", "联机", "公开", "私密", "休闲", "实战",
    "娱乐", "对战", "教学", "双人", "四人", "混战", "格斗", "街机", "世嘉", "经典", "怀旧",
    "测试", "大厅", "比赛", "锦标赛", "死斗", "激战", "血战", "决战", "最终", "巅峰", "冲分",
    "上分", "风华圆舞阵", "魔古忌流", "炼狱焦", "邪王炎杀", "灵剑", "旗舰", "过招", "周末",
})

_URL_RE = re.compile(
    r"(?i)(https?://|www\.|t\.me/|discord\.gg/|"
    r"[a-z0-9\-]{2,}\.(com|cn|net|org|vip|top|xyz|cc|me|io|tv|gg|la|app|site|shop|store|info|biz)\b)"
)
_CONTACT_AD_RE = re.compile(
    r"(?i)(加\s*[v微wxq]|微\s*信|v\s*x\s*[号:：0-9a-z]|w\s*x\s*[号:：0-9a-z]|"
    r"q\s*q\s*[号群:：0-9]|扣\s*扣\s*[号群:：0-9]|企\s*鹅\s*[号群:：0-9])"
)
_LONG_DIGITS_RE = re.compile(r"\d{5,}")
_BYPASS_SKIP_CHARS = frozenset(" \t\r\n\u3000-_.,*#@/\\|~·!?+=:;()[]{}<>\"'`")
_PURE_ASCII_RE = re.compile(r"^[a-z0-9\s\-']+$")


def derive_player_nickname(player_id: str) -> str:
    """Deterministically derive an abuse-proof Yu Yu Hakusho combo title from Ed25519 player_id."""
    pid = (player_id or "0000").strip().lower()
    digest = hashlib.sha256(f"YYH-NICK-V1:{pid}".encode("utf-8")).digest()
    pre = NICK_PREFIXES[int.from_bytes(digest[0:2], "big") % len(NICK_PREFIXES)]
    suf = NICK_SUFFIXES[int.from_bytes(digest[2:4], "big") % len(NICK_SUFFIXES)]
    tag = (pid[:4] or "0000").upper()
    return f"{pre}·{suf}#{tag}"


class RoomNameFilter:
    """Fast zero-dependency CN/EN DFA Trie + Word-Boundary + Anti-Ad Room Name Filter."""

    def __init__(
        self,
        cn_path: Path = CN_WORDLIST_PATH,
        en_path: Path = EN_WORDLIST_PATH,
    ) -> None:
        self._cn_trie: dict[str, object] = {}
        self._en_exact: set[str] = set()
        self._en_compact: set[str] = set()  # >=4 chars for obfuscated f.u.c.k checks
        self.cn_count: int = 0
        self.en_count: int = 0
        self._load(cn_path, en_path)

    def _add_cn_term(self, term: str) -> None:
        w = unicodedata.normalize("NFKC", term).strip().lower()
        if len(w) < 2:
            return
        # Route pure ASCII words to English word-boundary set so they never substring-collide
        if _PURE_ASCII_RE.match(w):
            self._add_en_term(w)
            return
        if w in SAFE_GAME_TERMS:
            return
        # Remove punctuation inside lexicon entry so DFA matching matches cleaned flow
        cleaned = "".join(ch for ch in w if ch not in _BYPASS_SKIP_CHARS)
        if len(cleaned) < 2 or cleaned in SAFE_GAME_TERMS:
            return
        cur = self._cn_trie
        for ch in cleaned:
            nxt = cur.get(ch)
            if nxt is None:
                nxt = {}
                cur[ch] = nxt
            cur = nxt  # type: ignore[assignment]
        if not cur.get("_end"):
            cur["_end"] = True
            self.cn_count += 1

    def _add_en_term(self, term: str) -> None:
        w = unicodedata.normalize("NFKC", term).strip().lower()
        if len(w) < 3:
            return
        if w not in self._en_exact:
            self._en_exact.add(w)
            self.en_count += 1
        compact = re.sub(r"[^a-z0-9]", "", w)
        if len(compact) >= 4:
            self._en_compact.add(compact)

    def _load(self, cn_path: Path, en_path: Path) -> None:
        for extra in EXTRA_CN_AD_TERMS:
            self._add_cn_term(extra)
        if cn_path.is_file():
            for line in cn_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line and not line.startswith("#"):
                    self._add_cn_term(line)
        if en_path.is_file():
            for line in en_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line and not line.startswith("#"):
                    self._add_en_term(line)

    def _has_cn_violation(self, norm_lower: str) -> bool:
        n = len(norm_lower)
        for i in range(n):
            ch0 = norm_lower[i]
            if ch0 in _BYPASS_SKIP_CHARS:
                continue
            cur = self._cn_trie
            j = i
            while j < n:
                ch = norm_lower[j]
                if ch in _BYPASS_SKIP_CHARS:
                    j += 1
                    continue
                nxt = cur.get(ch)
                if nxt is None:
                    break
                cur = nxt  # type: ignore[assignment]
                if cur.get("_end"):
                    return True
                j += 1
        return False

    def _has_en_violation(self, norm_lower: str) -> bool:
        # 1. Exact token match (handles multi-word phrases and single English words cleanly)
        tokens = re.findall(r"[a-z0-9']+", norm_lower)
        if not tokens:
            return False
        for tok in tokens:
            if tok in self._en_exact:
                return True
        for i in range(len(tokens) - 1):
            if f"{tokens[i]} {tokens[i + 1]}" in self._en_exact:
                return True
        # 2. Catch single-letter-separated obfuscations like "f.u.c.k" or "s h i t"
        if len(tokens) >= 4 and all(len(t) == 1 for t in tokens[:4]):
            joined = "".join(t for t in tokens if len(t) == 1)
            for bad in self._en_compact:
                if bad in joined:
                    return True
        return False

    def sanitize_and_validate(self, raw_name: str, fallback: str = "魔强切磋房") -> tuple[bool, str, str]:
        """Validate & normalize a custom room name.

        Returns `(ok, clean_name, error_message)`.
        """
        raw = str(raw_name or "")
        # Strip zero-width & control chars, normalize fullwidth -> halfwidth
        cleaned = "".join(
            ch for ch in unicodedata.normalize("NFKC", raw)
            if ch.isprintable() and not unicodedata.category(ch).startswith("C")
        )
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            fb = re.sub(r"\s+", " ", str(fallback or "魔强切磋房")).strip()[:20]
            return True, fb or "魔强切磋房", ""
        if len(cleaned) < 2:
            return False, "", "房间名称至少需要 2 个字符"
        if len(cleaned) > 20:
            cleaned = cleaned[:20].rstrip()
        if _URL_RE.search(cleaned):
            return False, "", "房间名称不能包含网址或域名"
        if _CONTACT_AD_RE.search(cleaned):
            return False, "", "房间名称不能包含微信/QQ/联系方式等广告信息"
        if _LONG_DIGITS_RE.search(cleaned) or sum(ch.isdigit() for ch in cleaned) >= 6:
            return False, "", "房间名称不能包含连续或过多数字（防群号/广告）"
        low = cleaned.lower()
        if self._has_cn_violation(low) or self._has_en_violation(low):
            return False, "", "房间名称包含违禁或敏感词，请更换后重试"
        return True, cleaned, ""


_DEFAULT_FILTER: RoomNameFilter | None = None


def get_room_name_filter() -> RoomNameFilter:
    global _DEFAULT_FILTER
    if _DEFAULT_FILTER is None:
        _DEFAULT_FILTER = RoomNameFilter()
    return _DEFAULT_FILTER


def validate_room_name(raw_name: str, fallback: str = "魔强切磋房") -> tuple[bool, str, str]:
    return get_room_name_filter().sanitize_and_validate(raw_name, fallback=fallback)
