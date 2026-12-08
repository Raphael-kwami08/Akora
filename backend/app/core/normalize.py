"""Text front-end that runs BEFORE speech synthesis.

TTS models read letters and digits using the rules of one language, so English
words, names, numbers and phone numbers come out as nonsense. This module splits
the text into spans and says how each should be spoken:

    NATIVE   words in the selected Ghanaian language, left as written
    ENGLISH  English words (phone, laptop, University...) -> English voice
    NAME     capitalised words we cannot classify (policy decides, see name_policy)
    NUMBER   1,234 / 20 / 3.5  -> English words ("one thousand, two hundred and thirty-four")
    PHONE    0551278112       -> digit by digit in groups ("zero five five, one two seven, ...")
    MONEY    GH₵20            -> "twenty cedis"

IMPORTANT LIMITS
- The word lists below are SEED lists written without a fluent reviewer. A Twi/Ewe/Ga
  speaker must review the NATIVE override list and extend the English and name lists.
- Numbers are read in English words. Twi/Ewe/Ga number words need a speaker-verified
  table before they can be used; until then English is a deliberate, visible default.
- Word-level language detection is heuristic. Words that exist in both languages can
  be misclassified; every rule here should be tested against real sentences.
"""
import re
from dataclasses import dataclass, field
from enum import Enum


class Kind(str, Enum):
    NATIVE = "native"
    ENGLISH = "english"
    NAME = "name"
    NUMBER = "number"
    PHONE = "phone"
    MONEY = "money"
    GAP = "gap"          # whitespace / punctuation between tokens


@dataclass(frozen=True)
class Span:
    kind: Kind
    text: str
    spoken: str | None = None   # English reading for NUMBER / PHONE / MONEY


# ------------------------------------------------------------------ lexicon
_ENGLISH_SEED = """
phone phones laptop computer internet email message messages data network airtime
facebook whatsapp instagram twitter google youtube online website app apps
university college school office hospital bank account money mobile number
bus car taxi train airport station ticket hotel restaurant shop store
meeting document documents password username login camera television radio
good morning afternoon evening night hello thanks thank please sorry okay
welcome friend family father mother brother sister manager director president
monday tuesday wednesday thursday friday saturday sunday january february
march april june july august september october november december
water food time today tomorrow yesterday week month year people city country
ghana accra kumasi tamale london america england nigeria
science technology business engineering medicine law
"""
_ENGLISH_FUNCTION_SEED = "of in on at to and the for by is it my an a"

# Twi/Ewe/Ga words that look like English or are very short. They always win
# over the English list. SEED ONLY: a fluent speaker must review and extend this.
_NATIVE_OVERRIDE_SEED = """
me wo no na ne so do to mu ho bi ba ka di ku pa de sa ma yi fa te da ni
nu bɛ kɔ fie
"""

# Ghanaian names/places that should keep native pronunciation. SEED ONLY.
_GHANA_NAMES_SEED = """
kumasi accra tamale takoradi koforidua sunyani bolgatanga tema ghana ashanti asante
kofi ama kwame akosua yaw abena kwabena adwoa kojo akua
kwami kwaku kwesi kwadwo yaa esi afua araba aba kobina kojo fiifi kwamena nana
"""


# English / Western first names, including names Ghanaians read the English way
# (biblical, English-word names). SEED ONLY: extend it with names your users type.
_ENGLISH_NAMES_SEED = """
raphael michael gabriel john james david daniel joseph samuel peter paul mark matthew luke
andrew thomas stephen philip simon timothy nathaniel jonathan joshua benjamin isaac jacob
emmanuel eric frank george patrick francis albert richard robert william charles henry
edward anthony victor vincent kenneth godfred godwin felix ernest dennis nicholas
mary elizabeth sarah rebecca ruth esther rachel hannah abigail deborah naomi lydia martha
grace mercy patience comfort gifty joy faith hope charity blessing prince princess precious
jennifer linda susan sandra rita vida dorothy beatrice cynthia felicia priscilla janet joyce
christiana christabel gloria juliana florence agnes theresa margaret veronica angela
"""

def _words(block: str) -> set[str]:
    return set(block.split())


@dataclass
class Lexicon:
    english: set[str] = field(default_factory=lambda: _words(_ENGLISH_SEED))
    english_function: set[str] = field(default_factory=lambda: _words(_ENGLISH_FUNCTION_SEED))
    native_override: set[str] = field(default_factory=lambda: _words(_NATIVE_OVERRIDE_SEED))
    ghana_names: set[str] = field(default_factory=lambda: _words(_GHANA_NAMES_SEED))
    english_names: set[str] = field(default_factory=lambda: _words(_ENGLISH_NAMES_SEED) | {"london", "america", "england"})
    # Big optional English dictionary (e.g. /usr/share/dict/words). Only words of 4+ letters
    # count, and the native lists always win over it.
    english_loose: set[str] = field(default_factory=set)

    @classmethod
    def from_files(cls, english_path: str | None = None, native_path: str | None = None) -> "Lexicon":
        """english_path: one English word per line. native_path: plain text in the target
        language (words are taken from it and always count as native)."""
        lex = cls()
        if english_path:
            with open(english_path, encoding="utf-8", errors="ignore") as f:
                lex.english_loose = {w.strip().lower() for w in f if w.strip().isalpha() and len(w.strip()) >= 4}
        if native_path:
            with open(native_path, encoding="utf-8") as f:
                lex.native_override |= {m.group().lower() for m in re.finditer(r"[^\W\d_]+", f.read())}
        lex.english -= lex.native_override
        lex.english_loose -= lex.native_override
        return lex

    def __post_init__(self):
        # A name that is in both lists is treated as a Ghanaian name (native).
        self.english -= self.ghana_names


NATIVE_CHARS = set("ɛɔŋɖƒɣʋ")

# Letters that are not part of a language's own spelling, so a word containing one is
# not a native word (it is English or another foreign word). Only languages whose
# alphabet has been confirmed are listed; add Ewe and Ga after a speaker confirms theirs.
FOREIGN_LETTERS = {"tw": set("cjqvxz")}

# Letter pairs that English spelling uses but Twi spelling does not (checked on words of
# 4+ letters, after the native lists). Same rule as above: only confirmed languages.
FOREIGN_SEQUENCES = {"tw": ("ph", "th", "ck", "sh", "ch", "ll", "ss", "ff", "pp", "tt")}

# ------------------------------------------------------------------ numbers
_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
         "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def int_to_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _TENS[t] + (f"-{_ONES[o]}" if o else "")
    if n < 1000:
        h, r = divmod(n, 100)
        return f"{_ONES[h]} hundred" + (f" and {int_to_words(r)}" if r else "")
    for size, name in ((10**9, "billion"), (10**6, "million"), (10**3, "thousand")):
        if n >= size:
            q, r = divmod(n, size)
            tail = f" {'and ' if r < 100 else ''}{int_to_words(r)}" if r else ""
            return f"{int_to_words(q)} {name}{tail}"
    raise ValueError(n)  # unreachable


def number_to_words(text: str) -> str:
    cleaned = text.replace(",", "")
    whole, _, frac = cleaned.partition(".")
    out = int_to_words(int(whole))
    if frac:
        out += " point " + " ".join(_ONES[int(d)] for d in frac)
    return out


def phone_to_words(text: str) -> str:
    digits = re.sub(r"\D", "", text)
    plus = "plus " if text.strip().startswith("+") else ""
    written = [g for g in re.split(r"[\s-]+", text.strip().lstrip("+")) if g]
    if len(written) >= 2 and "".join(written) == digits:   # keep the writer's grouping
        return plus + ", ".join(" ".join(_ONES[int(d)] for d in g) for g in written)
    if len(digits) == 10:
        sizes = [3, 3, 4]
    elif len(digits) == 12 and digits.startswith("233"):
        sizes = [3, 2, 3, 4]
    else:
        sizes = [3] * (len(digits) // 3) + ([len(digits) % 3] if len(digits) % 3 else [])
    groups, i = [], 0
    for s in sizes:
        groups.append(" ".join(_ONES[int(d)] for d in digits[i:i + s]))
        i += s
    return plus + ", ".join(groups)


def money_to_words(text: str) -> str:
    amount = re.sub(r"^(?:GH[₵SC]|₵)\s?", "", text.strip()).replace(",", "")
    whole, _, pesewas = amount.partition(".")
    n = int(whole)
    out = f"{int_to_words(n)} {'cedi' if n == 1 else 'cedis'}"
    if pesewas:
        p = int(pesewas.ljust(2, "0"))
        if p:
            out += f", {int_to_words(p)} {'pesewa' if p == 1 else 'pesewas'}"
    return out


# ------------------------------------------------------------------ tokenising
_TOKEN = re.compile(
    r"""
    (?P<money>(?:GH[₵SC]|₵)\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)
  | (?P<phone>\+233[\s-]?\d{2}[\s-]?\d{3}[\s-]?\d{4}
             |(?<![\d,.])0\d{2}[\s-]?\d{3}[\s-]?\d{4}(?!\d)
             |(?<![\d,.])0\d{3}[\s-]?\d{3}[\s-]?\d{3}(?!\d)
             |\d{7,})
  | (?P<number>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)
  | (?P<word>[^\W\d_]+(?:['’][^\W\d_]+)*)
  | (?P<gap>(?:[^\w+₵]|\+(?!233)|₵(?!\s?\d))+|_+)
    """,
    re.VERBOSE,
)

_FUNCTION = "function"  # internal marker resolved in a second pass


def _classify_word(word: str, lex: Lexicon, sentence_start: bool, language: str | None = None) -> str:
    lower = word.lower()
    if any(ch in NATIVE_CHARS for ch in lower):
        return Kind.NATIVE
    if lower in lex.native_override:
        return Kind.NATIVE
    if lower in lex.ghana_names:
        return Kind.NATIVE
    if lower in lex.english_names:
        return Kind.ENGLISH
    if lower in lex.english and len(lower) >= 3:
        return Kind.ENGLISH
    if language in FOREIGN_LETTERS and any(ch in FOREIGN_LETTERS[language] for ch in lower):
        return Kind.ENGLISH
    if language in FOREIGN_SEQUENCES and len(lower) >= 4 and any(q in lower for q in FOREIGN_SEQUENCES[language]):
        return Kind.ENGLISH
    if lower in lex.english_loose:
        return Kind.ENGLISH
    if lower in lex.english_function:
        return _FUNCTION
    if len(word) >= 2 and word.isupper():     # acronyms: MTN, ID, GCB
        return Kind.ENGLISH
    if word[0].isupper() and not sentence_start:
        return Kind.NAME
    return Kind.NATIVE


def segment(text: str, lex: Lexicon | None = None, name_policy: str = "native",
            language: str | None = None) -> list[Span]:
    """Split text into spans. A word's language never depends on its capital letters.
    language ("tw") switches on spelling rules for that language. name_policy decides
    capitalised words that match nothing: "native" (default) or "english"."""
    if name_policy not in ("native", "english"):
        raise ValueError("name_policy must be 'native' or 'english'")
    lex = lex or Lexicon()

    raw: list[list] = []          # [kind, text]
    sentence_start = True
    for m in _TOKEN.finditer(text):
        tok = m.group()
        group = m.lastgroup
        if group == "word":
            raw.append([_classify_word(tok, lex, sentence_start, language), tok])
            sentence_start = False
        elif group == "gap":
            raw.append([Kind.GAP, tok])
            if re.search(r"[.!?\n]", tok):
                sentence_start = True
        else:
            raw.append([Kind(group), tok])
            sentence_start = False

    # Second pass: short English function words ("of", "the") only count as English
    # when they sit next to an English word.
    word_idx = [i for i, (k, _) in enumerate(raw) if k not in (Kind.GAP,)]
    for pos, i in enumerate(word_idx):
        if raw[i][0] == _FUNCTION:
            neighbours = [raw[word_idx[p]][0] for p in (pos - 1, pos + 1) if 0 <= p < len(word_idx)]
            raw[i][0] = Kind.ENGLISH if Kind.ENGLISH in neighbours else Kind.NATIVE
    # Names next to English words ("University of Ghana") follow the English reading.
    for pos, i in enumerate(word_idx):
        if raw[i][0] == Kind.NAME:
            neighbours = [raw[word_idx[p]][0] for p in (pos - 1, pos + 1) if 0 <= p < len(word_idx)]
            if Kind.ENGLISH in neighbours:
                raw[i][0] = Kind.ENGLISH
    name_kind = Kind.ENGLISH if name_policy == "english" else Kind.NATIVE
    for item in raw:
        if item[0] == Kind.NAME:
            item[0] = name_kind

    spans: list[Span] = []
    for kind, tok in raw:
        kind = Kind(kind)
        if kind == Kind.NUMBER:
            spans.append(Span(kind, tok, number_to_words(tok)))
        elif kind == Kind.PHONE:
            spans.append(Span(kind, tok, phone_to_words(tok)))
        elif kind == Kind.MONEY:
            spans.append(Span(kind, tok, money_to_words(tok)))
        else:
            spans.append(Span(kind, tok))

    # Merge runs of NATIVE or ENGLISH words separated only by plain whitespace.
    merged: list[Span] = []
    i = 0
    while i < len(spans):
        cur = spans[i]
        if cur.kind in (Kind.NATIVE, Kind.ENGLISH):
            text_acc = cur.text
            j = i + 1
            while (j + 1 < len(spans) and spans[j].kind == Kind.GAP and spans[j].text.strip() == ""
                   and spans[j + 1].kind == cur.kind):
                text_acc += spans[j].text + spans[j + 1].text
                j += 2
            merged.append(Span(cur.kind, text_acc))
            i = j
        else:
            merged.append(cur)
            i += 1
    return merged


# ------------------------------------------------------------------ rendering
def to_segments(spans: list[Span]) -> list[tuple[str, str]]:
    """Return [("native"|"english", text_to_speak)], merging neighbours of the same
    language. Punctuation stays attached to the segment before it. Use this to
    synthesise each segment with the right voice and join the audio."""
    segs: list[list[str]] = []
    for sp in spans:
        if sp.kind == Kind.GAP:
            if segs:
                segs[-1][1] += sp.text
            else:
                segs.append(["native", sp.text])
            continue
        lang = "native" if sp.kind == Kind.NATIVE else "english"
        spoken = sp.spoken if sp.spoken is not None else sp.text
        if segs and segs[-1][0] == lang:
            segs[-1][1] += spoken
        else:
            segs.append([lang, spoken])
    return [(lang, re.sub(r",(?=\S)", ", ", t) if lang == "english" else t) for lang, t in segs]


def to_bracket_markup(spans: list[Span]) -> str:
    """Wrap English segments in [ ], the code-switch markup used by stable-twi-tts."""
    out = []
    for lang, text in to_segments(spans):
        if lang == "english":
            core = text.rstrip()
            trailing = text[len(core):]
            lead = core[: len(core) - len(core.lstrip())]
            out.append(f"{lead}[{core.strip()}]{trailing}")
        else:
            out.append(text)
    return "".join(out)
