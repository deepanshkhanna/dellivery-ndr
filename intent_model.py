"""Optional local character n-gram intent triage, not a decision engine.

The positive labels are only topics for a follow-up question. Nothing returned
here authorizes a change, fills a field, identifies consent, or implies that the
customer wants a TMS write. Apply deterministic safety and consent first. If
used in shadow mode, retain aggregate labels/scores only, never source text or
features. The result score is a ranking heuristic, not a calibrated probability.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType
from typing import Literal, Mapping

Intent = Literal["reattempt", "address", "payment_mode"]
INTENTS: tuple[Intent, ...] = ("reattempt", "address", "payment_mode")

# Manually written, generic examples independent of the pilot conversations.
# Group names are labels; _outside examples model near-domain hard negatives.
_EXAMPLES = {
    "reattempt": (
        "try another delivery time",
        "can the courier come on a different day",
        "move the delivery window please",
        "would a later visit be possible",
        "could someone bring the parcel at a different hour",
        "change my delivery booking",
        "please arrange another doorstep attempt",
        "when else can you attempt delivery",
        "deliver earlier so someone can receive it",
        "shift the dropoff to another slot",
        "delivery ka time badal dijiye",
        "dusre din parcel bhej sakte ho",
        "dobara delivery ka time rakhna hai",
        "mere liye doosra time mil sakta hai",
        "courier phir se kab aa sakta hai",
        "delivery ko thoda late kar sakte hain",
        "delivery kisi aur din karwa do",
        "parcel dubara bhejane ka time batayein",
        "डिलीवरी का समय बदल दीजिए",
        "कूरियर किसी और दिन आ सकता है",
        "पार्सल दोबारा भेजने का समय बताएं",
        "डिलीवरी के लिए दूसरा समय चाहिए",
        "थोड़ी देर बाद पार्सल भेजिए",
        "क्या किसी नए दिन डिलीवरी हो सकती है",
        "மறுபடியும் டெலிவரி செய்ய முடியுமா",
        "வேறு நேரத்தில் பார்சல் கொண்டு வர முடியுமா",
        "டெலிவரி நேரத்தை மாற்ற வேண்டும்",
        "மற்றொரு நாளில் கொண்டு வாருங்கள்",
        "பார்சலை வேறு நாளில் அனுப்புங்கள்",
        "சற்று தாமதமாக டெலிவரி செய்யுங்கள்",
        "vera nerathula parcel kondu vaanga",
        "thirumba delivery panna mudiyuma",
        "innoru naal delivery venum",
        "delivery time maathanum",
    ),
    "address": (
        "my shipping address needs updating",
        "the destination details need a correction",
        "can i change the delivery location",
        "where do i enter the alternate drop location",
        "my house details have changed",
        "deliver this to a different place",
        "update the destination for the parcel",
        "please fix the incorrect postcode",
        "i entered the wrong address by mistake",
        "need to add a landmark to my address",
        "delivery ka pata badalna hai",
        "pata galat dala tha sahi karna hai",
        "parcel dusri jagah chahiye",
        "mujhe shipping location update karni hai",
        "pincode theek karwa do",
        "pate mein landmark add karna hai",
        "ghar ki location badal gayi hai",
        "naya pata kaise dein",
        "डिलीवरी का पता बदलवाना है",
        "मेरे घर के पते में सुधार करना है",
        "मैंने गलत पिनकोड डाल दिया",
        "पार्सल दूसरी जगह भेजना है",
        "पते में पास की निशानी जोड़नी है",
        "मेरे पते की जानकारी ठीक कर दीजिए",
        "எனது முகவரியை மாற்ற வேண்டும்",
        "தவறான முகவரியை சரி செய்ய முடியுமா",
        "பார்சலை வேறு இடத்திற்கு அனுப்புங்கள்",
        "அஞ்சல் குறியீட்டை திருத்த வேண்டும்",
        "வீட்டு முகவரியில் அடையாளத்தை சேர்க்க வேண்டும்",
        "புதிய முகவரியை எப்படி தருவது",
        "enna mugavari maathanum",
        "parcel vera idathukku anuppunga",
        "pincode thappa irukku mathanum",
        "addressla landmark add pannanum",
    ),
    "payment_mode": (
        "how can i pay electronically",
        "i want a cashless payment option",
        "can i change my payment method for this order",
        "could you share a payment link",
        "i would prefer to pay digitally",
        "can i pay by card before receiving it",
        "i want to switch the order to prepaid",
        "is an online payment option available",
        "can i use upi to pay for the parcel",
        "i need an electronic way to pay",
        "main online paise dena chahta hun",
        "cashless option kaise milega",
        "payment ka tareeka badalna hai",
        "payment link bhej sakte ho",
        "order ko prepaid karna chahta hu",
        "card se payment kar sakta hun",
        "upi se paise bhej sakta hu",
        "digitally payment karna hai",
        "मैं डिजिटल भुगतान करना चाहता हूं",
        "भुगतान का तरीका बदल सकता हूं",
        "क्या ऑनलाइन भुगतान का विकल्प है",
        "यूपीआई से पैसा भेज सकता हूं",
        "कार्ड से भुगतान करने का विकल्प चाहिए",
        "कृपया भुगतान लिंक भेजिए",
        "ஆன்லைனில் பணம் செலுத்த வேண்டும்",
        "பணம் செலுத்தும் முறையை மாற்ற முடியுமா",
        "கார்டு மூலம் பணம் செலுத்தலாமா",
        "கட்டண இணைப்பை அனுப்புங்கள்",
        "யுபிஐ மூலம் பணம் செலுத்தலாமா",
        "முன்பே பணம் கட்ட முடியுமா",
        "online la kaasu katta mudiyuma",
        "card la panam seluthanum",
        "upi la payment pannalaama",
        "payment link anuppa mudiyuma",
    ),
    "_outside": (
        "what is the status of my parcel",
        "when will the parcel reach me",
        "where is my parcel now",
        "package tracking does not work",
        "i already paid",
        "the payment link failed",
        "my card was charged twice",
        "i need a payment receipt",
        "please remove my name from the mailing list",
        "where is the courier office",
        "i cannot open the app",
        "i need to speak to an actual person",
        "how are you doing",
        "give me the latest cricket score",
        "what is the weather tomorrow",
        "my delivery arrived",
        "the item was broken",
        "how much does it cost",
        "my delivery is late",
        "why was my delivery late",
        "i missed the courier",
        "delivery ka status kya hai",
        "mera package abhi kahan hai",
        "payment ho gaya tha",
        "mujhe transaction ki receipt chahiye",
        "courier office ka pata kya hai",
        "payment link khul nahi raha hai",
        "delivery ab tak kyu nahi aayi",
        "parcel kis time aayega",
        "मेरा पार्सल कहां है",
        "भुगतान पूरा हो गया है",
        "रसीद कैसे मिलेगी",
        "कूरियर कार्यालय का पता क्या है",
        "मैच का स्कोर बताएं",
        "मेरा पार्सल देर से है",
        "என் பார்சல் இப்போது எங்கே உள்ளது",
        "நான் ஏற்கனவே பணம் கொடுத்துவிட்டேன்",
        "பணம் செலுத்தும் இணைப்பு வேலை செய்யவில்லை",
        "கூரியர் அலுவலக முகவரி என்ன",
        "பார்சல் எப்போது வரும்",
        "இன்றைய வானிலை எப்படி",
        "parcel enga irukku",
        "panam already kattiten",
        "delivery status enna",
    ),
}

# Deliberately over-abstain when edits include alternatives, corrections or
# negations; we do not decide what the customer wants on such turns.
_UNSAFE = re.compile(
    r"\b(?:stop|unsubscribe|opt[\s-]*out|no|nope|nah|not|never|without|"
    r"(?:don|doesn|didn|isn|wasn|couldn|wouldn|shouldn|can|won)['’]?t|cannot|"
    r"cancel\w*|refund\w*|discount\w*|cashback|free shipping|free delivery|"
    r"return|refus\w*|replac\w*|instead|rather|except|unless|alternatively|"
    r"otherwise|actually|ignore|correction|contrary|my mistake|or|only|but|"
    r"invoice|receipt|charged|already|track(?:ing)?|status|customer service|office|"
    r"human|supervisor|manager|idiot|useless|stupid|abuse|threaten|"
    r"nah[ií]n?|nahee[n]?|nhi|nai|mat|bina|balki|warna|"
    r"illa(?:i|ma)?|vēṇṭām|ven(?:dam|am)|vendam|mudiyath[au]|"
    r"maatten|pannath(?:inga|e)|pathilaga)\b"
    r"|नहीं|नही|नहि|(?<![\u0900-\u097f])न(?![\u0900-\u097f])|\bमत\b|बिना|बजाय|बल्कि|वरना|अन्यथा|वापस|रद्द|छूट|रिफंड|स्टॉप|रसीद|कार्यालय"
    r"|இல்லை|இல்லாம|வில்லை|வேண்டா|வேணா|முடியாது|மாட்டேன்|செய்யாத|நிறுத்த|ஸ்டாப்|ரத்து|திருப்பி|பதிலாக|அல்லது|தள்ளுபடி|அலுவலகம்|அலுவலக முகவரி|ஏற்கனவே",
    re.I,
)
# Any digit is a conservative stand-in for possible contact, address, account
# or date content. A deterministic parser can handle such details separately.
_MIN_SIMILARITY = 0.31
_MIN_MARGIN = 0.10
_CONTACT_OR_NUMBER = re.compile(r"[\d@#]|https?:|\bwww\.", re.I)
_FILLERS = frozenset(
    {
        "please",
        "pls",
        "plz",
        "kindly",
        "thanks",
        "thank",
        "yo",
        "hi",
        "hello",
        "ji",
        "bhai",
        "bhaiya",
        "kripya",
    }
)
# A broad domain check prevents extrapolating from shared words such as
# "update", "change" or "receive" on a turn without shipment context.
_DOMAIN = re.compile(
    r"\b(?:deliver\w*|courier|parcel|dropoff|reattempt|slot|driver|"
    r"shipment|shipping|address|post\s?code|pin\s?code|landmark|"
    r"reschedul\w*|pay\w*|prepaid|cashless|upi|card|cash|"
    r"pata|mugavari|panam|kaasu|paise)\b"
    r"|डिलीवरी|डिलिवरी|पार्सल|कूरियर|पता|पते|पिनकोड|निशानी|भुगतान|यूपीआई|ऑनलाइन"
    r"|டெலிவரி|பார்சல்|முகவரி|அஞ்சல் குறியீடு|பணம்|கட்டண|யுபிஐ|ஆன்லைன்",
    re.I,
)
# Cross-topic indicators only veto disagreement; they never assign a label.
_TOPIC_CUES = (
    re.compile(
        r"\b(?:slot|reschedule|rebook|timing|later|another day|tomorrow|different day|time badal|dusre din|kal|naalai|neram|nerathula)\b|समय|(?<![\u0900-\u097f])कल(?![\u0900-\u097f])|अगले दिन|வேறு நேர|நாளை|டெலிவரி நேர",
        re.I,
    ),
    re.compile(
        r"\b(?:address|postcode|pincode|landmark|pata|mugavari|drop location)\b|पता|पते|पिनकोड|முகவரி|அஞ்சல் குறியீடு|வேறு இட|மற்றொரு இட",
        re.I,
    ),
    re.compile(
        r"\b(?:pay|payment|prepaid|cashless|upi|digitally|card|paise|panam|kaasu)\b|भुगतान|पैसे|ऑनलाइन|यूपीआई|பணம்|கட்டணம்|யுபிஐ",
        re.I,
    ),
)


@dataclass(frozen=True, slots=True)
class IntentPrediction:
    label: Intent
    confidence: float


def _word_sequences(text: str) -> tuple[str, ...]:
    words, current = [], []
    for char in text:
        category = unicodedata.category(char)
        # Marks attach to an existing base; this preserves Indic vowels.
        if category.startswith("L") or (current and category.startswith("M")):
            current.append(char)
        elif current:
            words.append("".join(current))
            current.clear()
    if current:
        words.append("".join(current))
    return tuple(word for word in words if word not in _FILLERS)


def _features(words: tuple[str, ...]) -> Counter[str]:
    counter: Counter[str] = Counter()
    for word in words:
        padded = "^" + word + "$"
        for length in (2, 3, 4, 5):
            counter.update(padded[i : i + length] for i in range(len(padded) - length + 1))
    # Sparse ordered whole-word bigrams preserve disambiguating context.
    counter.update(" " + a + " " + b for a, b in zip(words, words[1:]))
    return counter


def _vector(counts: Counter[str], idf: Mapping[str, float]) -> dict[str, float]:
    v = {
        g: (1 + math.log(n)) * idf.get(g, 2) * (1.15 if len(g) > 3 else 1)
        for g, n in counts.items()
    }
    magnitude = math.sqrt(sum(w * w for w in v.values()))
    return {g: w / magnitude for g, w in v.items()} if magnitude else {}


@lru_cache(maxsize=1)
def _train() -> tuple[Mapping[str, float], Mapping[str, tuple[Mapping[str, float], ...]]]:
    samples = {
        label: [_features(_word_sequences(text)) for text in msgs]
        for label, msgs in _EXAMPLES.items()
    }
    docs: Counter[str] = Counter()
    for rows in samples.values():
        for v in rows:
            docs.update(v.keys())
    size = sum(map(len, samples.values()))
    idf = {g: 1 + math.log((size + 1) / (n + 1)) for g, n in docs.items()}
    mode = {
        label: tuple(MappingProxyType(_vector(v, idf)) for v in rows)
        for label, rows in samples.items()
    }
    return MappingProxyType(idf), MappingProxyType(mode)


def _similarities(words: tuple[str, ...]) -> Mapping[str, float]:
    idf, examples = _train()
    query = _vector(_features(words), idf)
    result: dict[str, float] = {}
    for label, vectors in examples.items():
        best, second = 0.0, 0.0
        for vector in vectors:
            score = sum(weight * vector.get(gram, 0.0) for gram, weight in query.items())
            if score > best:
                best, second = score, best
            elif score > second:
                second = score
        # A second example limits reliance on a single high-overlap utterance.
        result[label] = 0.82 * best + 0.18 * second
    return result


def classify(text: str) -> IntentPrediction | None:
    """Return a conservative topic suggestion, or abstain; performs no I/O.

    Suitable only for a clarification fallback or shadow evaluation. Do not
    invoke this as a substitute for policy handling STOP, refusal, abuse,
    conflicting instructions, slot validation, consent or other state.
    """
    if not isinstance(text, str) or not 8 <= len(text) <= 220:
        return None
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = normalized.replace("’", "'").replace("‘", "'")
    normalized = re.sub("[\u200c\u200d]", "", normalized)
    if (
        _CONTACT_OR_NUMBER.search(normalized)
        or _UNSAFE.search(normalized)
        or not _DOMAIN.search(normalized)
    ):
        return None
    clues = [label for label, cue in zip(INTENTS, _TOPIC_CUES) if cue.search(normalized)]
    if len(clues) > 1:
        return None
    words = _word_sequences(normalized)
    if len(set(words)) < 3:
        return None
    chars = sum(map(len, words))
    if chars < 10 or chars / len(normalized) < 0.4:
        return None
    scores = _similarities(words)
    ranked = sorted(INTENTS, key=scores.__getitem__, reverse=True)
    label = ranked[0]
    best = scores[label]
    other = max(scores[ranked[1]], scores["_outside"])
    if (clues and label not in clues) or best < _MIN_SIMILARITY or best - other < _MIN_MARGIN:
        return None
    return IntentPrediction(label=label, confidence=round(min(best, 1.0), 3))
