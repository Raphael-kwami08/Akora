from enum import Enum


class Language(str, Enum):
    TWI = "tw"    # Asante Twi first; Akuapem can be added as its own code later
    EWE = "ee"
    GA = "gaa"
    ENGLISH = "en"


GHANAIAN = (Language.TWI, Language.EWE, Language.GA)

_NAMES = {
    Language.TWI: "Twi",
    Language.EWE: "Ewe",
    Language.GA: "Ga",
    Language.ENGLISH: "English",
}


def display_name(lang: Language) -> str:
    return _NAMES[lang]
