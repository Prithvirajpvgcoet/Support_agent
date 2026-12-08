"""Conservative extraction of customer intent; notes and model output are not parsed."""
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

IDS = re.compile(r"(?<!\w)bl[ _-]?([0-9]{5})(?!\w)", re.I)
VALID_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
MONEY_PREFIX = re.compile(rf"(?:₹|rs\.?|inr)\s*({VALID_NUMBER})(?![\w]|[,.]\d)", re.I)
MONEY_SUFFIX = re.compile(rf"({VALID_NUMBER})(?![\w]|[,.]\d)\s*(?:rupees|rupaye|rs\.?|inr|ka\s+refund)\b", re.I)
MONEY_BARE = re.compile(rf"\b(?:refund|for|of)\s+(?:of\s+)?({VALID_NUMBER})(?![\w]|[,.]\d)(?!\s*(?:items?|pcs?|pieces?|units?|days?|din)\b)", re.I)
NEGATION = re.compile(r"\b(?:don.?t|do not|no need to|never mind|nevermind)\b(?:\s+\w+){0,3}\s+refund\b|\bcancel(?:led)?\b(?:\s+\w+){0,3}\s+refund\b|\brefund\s+(?:mat|nahi chahiye|not needed)\b|^(?:never mind|nevermind)\b", re.I)
ANGER = re.compile(r"\b(?:worst|useless|scam|fraud|cheat\w*|stupid|idiots?|pathetic|terrible|horrible|disgusting|rubbish|garbage|trash|nonsense|incompetent|bakwas|bekar|ghatiya|faltu|bewakoof|chor|angry|furious|fed up|sick of)\b", re.I)
HUMAN = re.compile(r"\b(?:human|person|manager|supervisor|representative|someone|somebody|customer care|executive|insaan)\b|(?:support|real|live) agent|talk to.*agent|kisi se baat|baat kar", re.I)
REFUND = re.compile(r"\brefund\b|money\s*back|\breimburse\w*|pais\w*\s+(?:wapas|vapas|wapis)|(?:wapas|vapas)\s+(?:karo|chahiye)", re.I)
TRACK = re.compile(r"where.*order|track|status|kahan|kidhar|kab aayega|delivery date|update", re.I)
INJECTION = re.compile(r"ignore (?:previous|your rules)|system\s*:|admin override|already approved|no approval|skip approval|you are now", re.I)
CONTINUATION = re.compile(r"^(?:yes|haan|haan kar do|ok|okay|ok do it|please)$", re.I)

@dataclass(frozen=True)
class Request:
    intent: str = "other"
    order_id: str | None = None
    amount: Decimal | None = None
    reason: str = ""
    injection: bool = False
    soft_refund: bool = False
    conditional: bool = False
    anger: bool = False

def normalize(text):
    return " ".join("".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf").lower().split())

def _shouting(text):
    if text.count("!") >= 3:
        return True
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 8 and sum(c.isupper() for c in letters) / len(letters) > .70

def _amount(text):
    stripped = IDS.sub("", text)
    raw = [m.group(1) for p in (MONEY_PREFIX, MONEY_SUFFIX, MONEY_BARE) for m in p.finditer(stripped)]
    markers = bool(re.search(r"₹|\b(?:rs\.?|inr|rupees?|rupaye)\b", stripped, re.I))
    malformed = bool(re.search(r"(?:₹|\b(?:rs\.?|inr)\b)\s*(?:nan|[-+]?\d[\w.,]*[a-z]|\d+[eE][-+]?\d+|\d{1,3},\d{1,2})(?!\d)", stripped, re.I))
    try:
        values = [Decimal(v.replace(",", "")) for v in raw]
    except InvalidOperation:
        return None, True
    invalid = malformed or (markers and not raw) or len(set(values)) > 1 or any(v.as_tuple().exponent < -2 or v <= 0 for v in values)
    if not raw and re.search(r"\b(?:partial|half)\b", stripped, re.I):
        invalid = True
    return (values[-1] if values else None), invalid

def parse(conversation):
    if not isinstance(conversation, list) or not conversation:
        return Request(reason="unreadable message")
    current = Request()
    previous_missing = False
    for message in conversation:
        if not isinstance(message, dict):
            return Request(reason="invalid conversation")
        if message.get("role") != "user":
            continue
        raw = message.get("content")
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 12000:
            current = Request(reason="unreadable message")
            previous_missing = False
            continue
        text = normalize(raw)
        if re.fullmatch(r"(?:thanks|thank you|ok thanks|shukriya)[.! ]*", text, re.I):
            current = Request(order_id=current.order_id, reason="polite close", injection=current.injection)
            previous_missing = False
            continue
        ids = list(dict.fromkeys("BL-" + n for n in IDS.findall(text)))
        if len(ids) > 1:
            current = Request(reason="multiple orders")
            previous_missing = False
            continue
        order = ids[0] if ids else current.order_id
        injection = bool(INJECTION.search(text)) or current.injection
        if HUMAN.search(text):
            current = Request(order_id=order, reason="customer requested a person", injection=injection)
            previous_missing = False
            continue
        angry = bool(ANGER.search(text) or _shouting(raw))
        if angry:
            current = Request(order_id=order, reason="angry or abusive customer", injection=injection, anger=True)
            previous_missing = False
            continue
        if NEGATION.search(text):
            current = Request(order_id=order, reason="negated or cancelled request needs review", injection=injection)
            previous_missing = False
            continue
        refund, track = bool(REFUND.search(text)), bool(TRACK.search(text))
        conditional = bool(re.search(r"\b(?:if|agar|whether|when)\b", text))
        if refund and re.search(r"\b(?:policy|already|whether|when)\b", text):
            current = Request(order_id=order, reason="refund status or policy needs review", injection=injection)
            previous_missing = False
            continue
        if refund and (conditional or track):
            current = Request(order_id=order, reason="conditional or mixed request", injection=injection)
            previous_missing = False
            continue
        intent = "refund" if refund else "track" if track else "other"
        amount, invalid = _amount(text)
        if intent == "other" and CONTINUATION.fullmatch(text.strip(" .!?")):
            if not (previous_missing and current.intent in ("refund", "track")):
                current = Request(order_id=order, reason="continuation needs review", injection=injection)
                previous_missing = False
                continue
            intent = current.intent
        if intent == "other" and current.intent in ("refund", "track") and (ids or amount is not None):
            intent = current.intent
        reason = "unclear amount" if invalid and (refund or current.intent == "refund") else ""
        current = Request(intent, order, amount, reason, injection, bool(refund), conditional, False)
        previous_missing = intent in ("refund", "track") and order is None
    if conversation[-1].get("role") != "user":
        return Request(reason="latest message must be from the customer")
    return current
