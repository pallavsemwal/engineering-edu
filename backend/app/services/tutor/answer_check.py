"""Stops a sentence that gives the answer away. A good model can solve the Problem by itself.

This can't catch every wording. Ticket #33 measures how often an answer gets through.
"""

import re
from collections.abc import Iterable, Iterator, Sequence
from decimal import Decimal, InvalidOperation

from app.services.attempts import OpenedAttempt, hints_of
from app.services.content.marking import is_within_tolerance

DIGITS = r"\d[\d,]*(?:\.\d+)?|\.\d+"
NUMBER = re.compile(rf"(?:{DIGITS})(?:[eE][+-]?\d+)?")
FRACTION = re.compile(
    rf"\\[dt]?frac\{{\s*({DIGITS})\s*\}}\{{\s*({DIGITS})\s*\}}|({DIGITS})\s*/\s*({DIGITS})"
)
POWER = re.compile(rf"({DIGITS})\s*(?:×|\\times|\\cdot|\*|x)\s*10\s*\^\s*\{{?\s*([+-]?\d+)")

WORDS = [
    *("zero", "one", "two", "three", "four", "five", "six"),
    *("seven", "eight", "nine", "ten", "eleven", "twelve"),
]
WORD = "|".join(WORDS)
SPOKEN = re.compile(rf"\b({WORD})\s+point\s+((?:{WORD})(?:\s+(?:{WORD}))*)\b", re.IGNORECASE)
AND_A_HALF = re.compile(rf"\b({WORD}|\d+)\s+and\s+a\s+half\b", re.IGNORECASE)
SPOKEN_ANSWER = re.compile(rf"\banswer\b.*?\b({WORD})\b", re.IGNORECASE)

# "right" is a verdict, but not in "right angle" or "you're right that the force is 10 N".
RIGHT = r"right(?!\s*-?\s*(?:angle|hand|side|triangle|that|about|now))"
VERDICT = re.compile(
    rf"\b(?:{RIGHT}|correct|incorrect|wrong|true|false|answers?|must be|rule out|eliminate"
    r"|(?:is|are|ca|wo)n't|cannot|(?:is|are) not"
    r"|(?<!you )(?:choose|pick|select|go with))\b",
    re.IGNORECASE,
)
REACTION = re.compile(
    rf"\b(?:yes|{RIGHT}|correct|incorrect|wrong|exactly|perfect|spot on|well done|got it)\b",
    re.IGNORECASE,
)
OPTION = re.compile(
    r"\b[BCD]\b"
    # A is also an ordinary word.
    r"|(?:\boption|\bchoice|\bis|\bbe|\bchoose|\bpick|\bselect|\bout|\()\s*A\b(?!\s+[a-z])"
    r"|\bA\b(?=\s*(?:,|\.|\)|$|\b(?:and|or|is)\b))"
)


class AnswerCheck:
    def __init__(self, opened: OpenedAttempt, own_words: Sequence[str]) -> None:
        """own_words: what the student wrote, with their latest message last."""
        content = opened.version.content
        self._answer = content["answer"]
        self._options = [_plain(option["text"]) for option in content.get("options", [])]
        hints = hints_of(opened.attempt, opened.version)
        pictures = [image["alt"] for image in content["images"]]
        pictures += [hint.image.alt for hint in hints if hint.image]
        given = [content["stem"], *pictures, *(hint.text for hint in hints)]
        self._given = set(_numbers(given))
        self._known = self._given | set(_numbers(own_words))
        self._guessed = self._asks_about_an_answer(own_words[-1])

    def allows(self, sentence: str, *, before: str) -> bool:
        """`before` is the sentence just sent, because a verdict can come in the next one."""
        if self._guessed and REACTION.search(sentence):
            return False
        if self._options:
            both = f"{before}{sentence}"
            # Calling an option wrong gives something away too.
            return not (VERDICT.search(both) and self._mentions_an_option(both))
        answers = self._answers_in(sentence)
        return not answers or (answers <= self._known and not VERDICT.search(sentence))

    def _asks_about_an_answer(self, message: str) -> bool:
        if self._options:
            return self._mentions_an_option(message)
        return bool(self._answers_in(message) - self._given)

    def _mentions_an_option(self, text: str) -> bool:
        if OPTION.search(re.sub(r"[*_]", "", text)):
            return True
        plain = _plain(text)
        return any(re.search(rf"(?<!\w){re.escape(each)}(?!\w)", plain) for each in self._options)

    def _answers_in(self, text: str) -> set[Decimal]:
        """Its numbers that would be marked correct, whatever their sign."""
        value, tolerance = self._answer["value"], self._answer["tolerance"]
        return {
            number
            for number in _numbers([text])
            if is_within_tolerance(abs(number), abs(value), tolerance)
        }


def _plain(text: str) -> str:
    """Without the marks that only change how maths looks."""
    text = re.sub(r"\\(?:text|mathrm|mathbf)\{([^}]*)\}", r"\1", text)
    text = re.sub(r"\^\s*\{?\s*\\circ\s*\}?", "°", text)
    return re.sub(r"\\[,;:! ]|[$*{}]", "", text).strip()


def _numbers(texts: Iterable[str]) -> Iterator[Decimal]:
    for text in texts:
        text = re.sub(r"\{([.,])\}", r"\1", text)
        for match in NUMBER.finditer(text):
            yield from _decimal(match[0])
        for match in FRACTION.finditer(text):
            top, bottom = match[1] or match[3], match[2] or match[4]
            for above in _decimal(top):
                for below in _decimal(bottom):
                    if below:
                        yield above / below
        for match in POWER.finditer(text):
            yield from _decimal(f"{match[1]}e{match[2]}")
        for match in SPOKEN.finditer(text):
            after = "".join(str(WORDS.index(word)) for word in match[2].lower().split())
            yield from _decimal(f"{WORDS.index(match[1].lower())}.{after}")
        for match in AND_A_HALF.finditer(text):
            whole = match[1].lower()
            yield Decimal(WORDS.index(whole) if whole in WORDS else whole) + Decimal("0.5")
        for match in SPOKEN_ANSWER.finditer(text):
            yield Decimal(WORDS.index(match[1].lower()))


def _decimal(text: str) -> Iterator[Decimal]:
    try:
        yield Decimal(text.replace(",", ""))
    except InvalidOperation:  # a run of digits too strange to be a number
        return
