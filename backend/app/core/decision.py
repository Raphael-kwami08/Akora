"""Pure decision logic: given the user's selected language and a detection
result, decide what the UI should do next. No I/O, fully unit-testable."""
from dataclasses import dataclass
from enum import Enum

from .detection import DetectionResult
from .languages import GHANAIAN, Language, display_name

MIN_CONFIDENCE = 0.6          # needed to act on a detection that disagrees with the selection
MIN_CONFIDENCE_AGREE = 0.30   # lower bar when detection agrees with what the user chose
MIN_MARGIN = 0.15             # top-vs-second gap; smaller means mixed or ambiguous text
SHORT_TEXT_WORDS = 2
SHORT_TEXT_CONFIDENCE = 0.9   # short inputs need near-certainty before we override the user


class Action(str, Enum):
    SPEAK = "speak"
    TRANSLATE_THEN_SPEAK = "translate_then_speak"
    MISMATCH_PROMPT = "mismatch_prompt"
    CONFIRM_LANGUAGE = "confirm_language"


@dataclass(frozen=True)
class Option:
    type: str                      # switch_language | translate_to_selected | treat_as
    language: Language | None
    label: str


@dataclass(frozen=True)
class Decision:
    action: Action
    detected: Language | None
    confidence: float
    message: str
    options: tuple[Option, ...] = ()


def _confirm(result: DetectionResult, message: str) -> Decision:
    options = tuple(
        Option("treat_as", lang, f"This is {display_name(lang)}")
        for lang in (*GHANAIAN, Language.ENGLISH)
    )
    return Decision(Action.CONFIRM_LANGUAGE, None, result.confidence, message, options)


def decide(selected: Language, result: DetectionResult, text: str) -> Decision:
    if selected not in GHANAIAN:
        raise ValueError("selected language must be Twi, Ewe or Ga")

    top, conf, margin = result.top.language, result.confidence, result.margin
    words = len(text.split())
    sel = display_name(selected)

    if top == selected:
        if conf >= MIN_CONFIDENCE_AGREE:
            return Decision(Action.SPEAK, top, conf, f"Generating {sel} speech.")
        return _confirm(result, f"We could not confirm this text is {sel}. Please tell us which language it is.")

    det = display_name(top)
    if words <= SHORT_TEXT_WORDS and conf < SHORT_TEXT_CONFIDENCE:
        return _confirm(result, "This text is very short, so we cannot be sure of its language. Please confirm it.")
    if margin < MIN_MARGIN:
        return _confirm(result, "This text may mix more than one language. Please tell us which one to use.")
    if conf < MIN_CONFIDENCE:
        return _confirm(result, "We could not identify the language of this text. Please confirm it.")

    if top == Language.ENGLISH:
        return Decision(
            Action.TRANSLATE_THEN_SPEAK, top, conf,
            f"This looks like English. We will translate it into {sel} so you can review it before speech is generated.",
        )
    return Decision(
        Action.MISMATCH_PROMPT, top, conf,
        f"This text looks like {det}, but you selected {sel}.",
        (
            Option("switch_language", top, f"Switch to {det} and generate speech"),
            Option("translate_to_selected", selected, f"Keep {sel} and translate the text into {sel}"),
        ),
    )
