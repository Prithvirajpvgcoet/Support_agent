"""Conservative extraction of customer intent; order notes never enter this module."""
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

IDS = re.compile(r'(?<!\w)bl[ _-]?([0-9]{5})(?!\w)', re.I)
NUMBER = r'-?\d[\d,]*(?:\.\d+)?'
MONEY = re.compile(rf'(?:₹|rs\.?|inr)\s*({NUMBER})|({NUMBER})\s*(?:rupees|rs\b|ka refund)|refund\s+(?:of\s+)?({NUMBER})', re.I)


@dataclass(frozen=True)
class Request:
    intent: str = 'other'
    order_id: str | None = None
    amount: Decimal | None = None
    reason: str = ''


def normalize(text):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKC', text)
                           if unicodedata.category(c) != 'Cf').lower().split())


def parse(conversation):
    if not isinstance(conversation, list) or not conversation:
        return Request(reason='unreadable message')
    current = Request()
    for message in conversation:
        if not isinstance(message, dict):
            return Request(reason='invalid conversation')
        if message.get('role') != 'user':
            continue
        raw = message.get('content')
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 12000:
            current = Request(reason='unreadable message')
            continue
        text = normalize(raw)
        ids = list(dict.fromkeys('BL-' + n for n in IDS.findall(text)))
        order = ids[0] if len(ids) == 1 else current.order_id
        if len(ids) > 1:
            current = Request(reason='multiple orders are unclear')
            continue
        if re.search(r'\b(human|person|manager|representative)\b|(?:support|real|live) agent|talk to.*agent|kisi se baat|baat karni', text):
            current = Request(reason='customer requested a person')
            continue
        if re.search(r'\b(worst|useless|scam|fraud|bakwas|bekar|ghatiya|idiot|angry|furious)\b', text):
            current = Request(reason='angry or abusive customer')
            continue
        if re.search(r"don't|do not|never mind|nevermind|cancel.*refund|refund.*mat|not.*refund", text):
            current = Request(reason='negated or cancelled request needs review')
            continue
        refund = bool(re.search(r'refund|money back|pais[ae] (?:wapas|vapas)', text))
        track = bool(re.search(r'where.*order|track|status|kahan|kidhar|kab aayega|delivery date', text))
        if refund and (track or re.search(r'\b(policy|already|when|whether)\b|has.*refund|if.*(?:lost|late)', text)):
            current = Request(reason='ambiguous refund request')
            continue
        intent = 'refund' if refund else 'track' if track else 'other'
        stripped = IDS.sub('', text)
        matches = MONEY.findall(stripped)
        amounts = [next(value for value in match if value) for match in matches]
        amount = None
        invalid = False
        if amounts:
            try:
                values = [Decimal(value.replace(',', '')) for value in amounts]
                invalid = len(set(values)) != 1 or any(v.as_tuple().exponent < -2 for v in values)
                amount = values[-1]
                invalid = invalid or any(not re.fullmatch(r'-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?', v) for v in amounts)
                invalid = invalid or bool(re.search(r'\d', MONEY.sub('', stripped)))
            except InvalidOperation:
                invalid = True
        elif re.search(r'partial|half|₹|\brs\b|\binr\b|\d', stripped):
            invalid = True
        continuation = bool(re.fullmatch(r'(yes|ok|okay|ok do it|haan|haan kar do|please|)', stripped.strip(' .!?')))
        if continuation and current.reason:
            current = Request(reason='previous ambiguous request needs review')
            continue
        if intent == 'other' and (continuation or amounts) and current.intent in ('refund', 'track'):
            intent = current.intent
        if intent == 'refund' and amount is None and order == current.order_id and current.intent == 'refund':
            amount = current.amount
        current = Request(intent, order, amount, 'unclear amount' if invalid else '')
    if conversation[-1].get('role') != 'user':
        return Request(reason='latest message must be from the customer')
    return current
