import re
from dataclasses import dataclass


BUSINESS_KEYWORDS = (
    "商务", "合作", "business", "商单", "商务合作", "品牌合作", "工作", "联系", "contact",
    "品牌对接", "对接", "品牌", "备注",
)
WEAK_WECHAT_PREFIXES = ("vx", "wx", "v", "微信", "威信", "wechat", "工作微信", "商务微信", "联系微信", "加微", "加v", "工作v", "商务v", "合作v", "卫星")
CHAR_REPLACEMENTS = {
    "０": "0",
    "１": "1",
    "２": "2",
    "３": "3",
    "４": "4",
    "５": "5",
    "６": "6",
    "７": "7",
    "８": "8",
    "９": "9",
    "⓿": "0",
    "①": "1",
    "②": "2",
    "③": "3",
    "④": "4",
    "⑤": "5",
    "⑥": "6",
    "⑦": "7",
    "⑧": "8",
    "⑨": "9",
    "❶": "1",
    "❷": "2",
    "❸": "3",
    "❹": "4",
    "❺": "5",
    "❻": "6",
    "❼": "7",
    "❽": "8",
    "❾": "9",
    "➊": "1",
    "➋": "2",
    "➌": "3",
    "➍": "4",
    "➎": "5",
    "➏": "6",
    "➐": "7",
    "➑": "8",
    "➒": "9",
    "零": "0",
    "〇": "0",
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
    "壹": "1",
    "贰": "2",
    "叁": "3",
    "肆": "4",
    "伍": "5",
    "陆": "6",
    "柒": "7",
    "捌": "8",
    "玖": "9",
    "＋": "+",
    "＠": "@",
    "：": ":",
    "（": "(",
    "）": ")",
    "－": "-",
    "—": "-",
}


@dataclass(frozen=True)
class ExtractedContact:
    contact_type: str
    contact_value: str
    context_snippet: str
    confidence: str
    source_field: str


EMAIL_RE = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?![\w.-])")
OBFUSCATED_EMAIL_RE = re.compile(
    r"([A-Za-z0-9._%+-]+)\s*(?:\[at\]|\(at\)| at )\s*([A-Za-z0-9.-]+)\s*(?:\[dot\]|\(dot\)| dot )\s*([A-Za-z]{2,})",
    re.IGNORECASE,
)
WECHAT_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:vx|wx|微信|威信|wechat|工作微信|商务微信|联系微信|加微|工作|商务|合作|联系|私信|contact|品牌对接|品牌|对接|同款|招商|商合|收徒)\s*[#:：]?\s*([A-Za-z0-9_-]{5,30})(?!@)",
    re.IGNORECASE,
)
WECHAT_WEAK_RE = re.compile(
    r"(?:[:：]\s*|(?:\+?V|VX|WX|加V|卫星)\s*[:：]\s*|备注品牌[)）]?\s*[:：]?\s*)([_A-Za-z0-9-]{5,30})(?!@)",
    re.IGNORECASE,
)
# Bare colon + ID — in Douyin bios, 「：xnyh2025」is almost always a contact.
# Requires letter-start to avoid matching Chinese text after colons.
WECHAT_COLON_RE = re.compile(
    r"[:：]\s*([A-Za-z][A-Za-z0-9_-]{4,29})(?![A-Za-z0-9_@])",
)
# Reverse pattern: ID immediately followed by （备注...） or （本人） e.g. 「zzhuihui_(备注品牌）」
WECHAT_BEIZHU_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z0-9_][A-Za-z0-9_-]{4,29})\s*[（(](?:备注|本人)",
)
# Emoji contact signals: 💌 envelope, 🈴 合 emoji, 📨📧✉ mail icons
WECHAT_EMOJI_RE = re.compile(
    r"(?:🈴|💌|📨|📧|✉)\s*[:：]?\s*([A-Za-z0-9_][A-Za-z0-9_-]{4,29})(?![A-Za-z0-9_@])",
)
# ID followed by pointing emoji 👆👇 — means "look here, this is my contact"
WECHAT_POINT_RE = re.compile(
    r"([A-Za-z0-9_][A-Za-z0-9_-]{5,29})(?:👆|👇|⬆|⬇)",
)
# Trailing contact: Chinese/emoji text ends, then a bare alphanumeric ID sits at the tail.
# Requires mix of letters+digits to avoid matching pure English words or random numbers.
WECHAT_TRAILING_RE = re.compile(
    r"[\u4e00-\u9fff\uff01-\uff5e！。？，、）」】》❤️🙏💕✨🌟🔥💪🎁😊💗🩵🩷😍🫡👆]"
    r"\s*([A-Za-z][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)\s*$",
)
QQ_RE = re.compile(r"(?:qq|Q|企鹅)\s*[:：]?\s*(\d{5,12})", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d[-\s]?\d{4}[-\s]?\d{4})(?!\d)")
XHS_RE = re.compile(r"(?:小红书|小红薯|xhs)\s*[:：]?\s*([A-Za-z0-9_-]{3,30})", re.IGNORECASE)


def _window(text: str, start: int, end: int, size: int = 50) -> str:
    return text[max(0, start - size) : min(len(text), end + size)]


def _normalize_obfuscated_text(text: str) -> str:
    return "".join(CHAR_REPLACEMENTS.get(char, char) for char in text)


def _confidence(context: str) -> str:
    lowered = context.lower()
    if any(keyword.lower() in lowered for keyword in BUSINESS_KEYWORDS):
        return "high"
    return "medium" if context.strip() else "low"


def _append(results: list[ExtractedContact], contact_type: str, value: str, context: str, source_field: str) -> None:
    normalized = value.strip()
    if contact_type == "phone":
        normalized = re.sub(r"\D", "", normalized)
    results.append(
        ExtractedContact(
            contact_type=contact_type,
            contact_value=normalized,
            context_snippet=context.strip(),
            confidence=_confidence(context),
            source_field=source_field,
        )
    )


def _extract_emails(text: str, source_field: str) -> tuple[list[ExtractedContact], list[tuple[int, int]], set[str]]:
    results: list[ExtractedContact] = []
    spans: list[tuple[int, int]] = []
    values: set[str] = set()
    for match in OBFUSCATED_EMAIL_RE.finditer(text):
        value = f"{match.group(1)}@{match.group(2)}.{match.group(3)}"
        _append(results, "email", value, _window(text, match.start(), match.end()), source_field)
        spans.append((match.start(), match.end()))
        values.add(value.lower())
    for match in EMAIL_RE.finditer(text):
        value = match.group(0)
        _append(results, "email", value, _window(text, match.start(), match.end()), source_field)
        spans.append((match.start(), match.end()))
        values.add(value.lower())
    return results, spans, values


def _overlaps_email(start: int, end: int, email_spans: list[tuple[int, int]]) -> bool:
    return any(start < email_end and end > email_start for email_start, email_end in email_spans)


def _extract_wechats(
    text: str,
    source_field: str,
    email_spans: list[tuple[int, int]],
    email_values: set[str],
) -> list[ExtractedContact]:
    results: list[ExtractedContact] = []
    seen_values: set[str] = set()

    def append_if_valid(match_value: str, start: int, end: int) -> None:
        value = match_value.strip()
        lowered = value.lower()
        if lowered in email_values or lowered in seen_values:
            return
        if _overlaps_email(start, end, email_spans):
            return
        if any(lowered in email for email in email_values):
            return
        seen_values.add(lowered)
        _append(results, "wechat", value, _window(text, start, end), source_field)

    # 1. Strong prefix match (商务/合作/微信/品牌对接/同款 etc.)
    for match in WECHAT_RE.finditer(text):
        append_if_valid(match.group(1), match.start(), match.end())

    # 2. Weak prefix match (bare colon, V:, 备注品牌 prefix) — needs keyword context
    for match in WECHAT_WEAK_RE.finditer(text):
        context = _window(text, match.start(), match.end(), size=40)
        context_lower = context.lower()
        if not any(
            keyword.lower() in context_lower
            for keyword in BUSINESS_KEYWORDS + WEAK_WECHAT_PREFIXES + ("备注品牌", "ping", "售后", "回复不及时")
        ):
            continue
        append_if_valid(match.group(1), match.start(), match.end())

    # 3. Bare colon + letter-starting ID — very common in Douyin bios (「：xnyh2025」)
    #    No keyword gate needed; the colon itself is the signal in Chinese text.
    for match in WECHAT_COLON_RE.finditer(text):
        append_if_valid(match.group(1), match.start(), match.end())

    # 4. ID followed by （备注...）or（本人） — reverse pattern (「zzhuihui_(备注品牌）」)
    for match in WECHAT_BEIZHU_RE.finditer(text):
        append_if_valid(match.group(1), match.start(), match.end())

    # 5. Emoji-signalled contacts: 💌QA0777QA💌, 🈴zhaolj1818, 📨findyyong
    for match in WECHAT_EMOJI_RE.finditer(text):
        append_if_valid(match.group(1), match.start(), match.end())

    # 6. ID + pointing emoji: wyc19892011👆
    for match in WECHAT_POINT_RE.finditer(text):
        append_if_valid(match.group(1), match.start(), match.end())

    # 7. Trailing bare ID after Chinese text — e.g. 「已开价jiemo20254685」
    #    Must contain both letters and digits to avoid false positives.
    for match in WECHAT_TRAILING_RE.finditer(text):
        value = match.group(1)
        if len(value) >= 6:
            append_if_valid(value, match.start(1), match.end(1))

    return results


def extract_contacts(text: str, source_field: str = "signature") -> list[ExtractedContact]:
    text = _normalize_obfuscated_text(text)
    results: list[ExtractedContact] = []

    emails, email_spans, email_values = _extract_emails(text, source_field)
    results.extend(emails)
    results.extend(_extract_wechats(text, source_field, email_spans, email_values))

    for pattern, contact_type, group in (
        (QQ_RE, "qq", 1),
        (PHONE_RE, "phone", 1),
        (XHS_RE, "xhs", 1),
    ):
        for match in pattern.finditer(text):
            _append(results, contact_type, match.group(group), _window(text, match.start(), match.end()), source_field)

    deduped: list[ExtractedContact] = []
    seen = set()
    for item in results:
        key = (item.contact_type, item.contact_value.lower())
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped
