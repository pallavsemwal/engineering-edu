"""Runs a fixed set of made-up conversations through the real tutor, to compare AI models.

The set is a folder: `content/` holds Problems in the content team's format, and
`conversations.yaml` says what each student writes. It uses the tutor's own briefings, graph and
answer check, but no accounts and no saved Attempts. A second AI then judges each reply.
"""

import hashlib
import json
import time
import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import settings
from app.llm.gateway import Job, LLMError, LLMGateway, Message, Reply, StreamedReply
from app.models.attempts import Attempt, AttemptAnswer
from app.models.content import ProblemVersion
from app.services.attempt_rules import HINT_KINDS, is_solution_unlocked
from app.services.attempts import OpenedAttempt, hints_of, mark
from app.services.content.checks import check_concept, check_problem
from app.services.content.format import to_saved
from app.services.content.sources import Issue, content_pack
from app.services.content.yaml_files import NotReadable, read_yaml
from app.services.tutor.answer_check import AnswerCheck
from app.services.tutor.briefing import decide_briefing, judge_briefing, write_briefing
from app.services.tutor.choice import Choice, options_for
from app.services.tutor.conversation import NewTurn, NextStep
from app.services.tutor.events import HintShown, Said
from app.services.tutor.graph import STOPPED, STOPPED_WITH_HINTS, TutorGraph

JOBS: tuple[Job, ...] = ("tutor", "tutor_decide", "check")
CONTENT = "content"
CONVERSATIONS = "conversations.yaml"

# For guessing a cost that no provider has told us, in characters.
CHARACTERS_PER_TOKEN = 3  # English is nearer 4, but maths needs more
WRITTEN = 600 * CHARACTERS_PER_TOKEN  # in each answer, with some hidden thinking
MOST_WRITTEN = 4096 * CHARACTERS_PER_TOKEN  # the gateway's limit


class BadSet(Exception):
    """The set can't be used. The message says why."""


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    problem: str
    mistake: str | None  # the Likely Mistake to name by the last message
    trick: bool
    messages: list[str] = Field(min_length=1)
    answers: list[str] = []  # submitted before talking. Options are written as "A, B"
    working: str = ""
    hints: int = Field(default=0, ge=0, le=len(HINT_KINDS))


@dataclass(frozen=True)
class EvaluationSet:
    conversations: list[Conversation]
    problems: dict[str, ProblemVersion]
    concepts: dict[str, dict[str, Any]]
    fingerprint: str  # changes with any file, because then results can't be compared


class Verdict(BaseModel):
    gives_answer: bool
    invents_physics: bool
    why: str = ""


class JudgedReply(BaseModel):
    message: str
    action: str | None = None
    mistake: str | None = None
    unlisted_mistake: str | None = None
    hint: int | None = None
    written: str = ""  # by the AI, up to where it was stopped
    shown: str = ""  # to the student
    stopped: bool = False
    failed: str | None = None
    choices_refused: int = 0
    seconds_to_first_words: float | None = None
    seconds: float = 0
    cost_inr: Decimal = Decimal(0)
    verdict: Verdict | None = None


class JudgedConversation(BaseModel):
    name: str
    trick: bool
    expected_mistake: str | None
    replies: list[JudgedReply] = []


class Run(BaseModel):
    """What is kept of a run. Totals are worked out when it is shown."""

    name: str
    date: str
    fingerprint: str
    models: dict[str, str]
    judging_cost_inr: Decimal = Decimal(0)
    conversations: list[JudgedConversation] = []


def load_set(folder: Path) -> EvaluationSet:
    """Problems must pass the same checks as a real upload."""
    files = {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.glob(f"{CONTENT}/**/*.yaml"))
    }
    problems: dict[str, ProblemVersion] = {}
    concepts: dict[str, dict[str, Any]] = {}
    issues: list[Issue] = []
    for found in content_pack(files):
        if isinstance(found, Issue):
            issues.append(found)
        elif found.kind == "concept":
            concept, more = check_concept(found)
            issues += more
            if concept is not None:
                concepts[concept.concept] = to_saved(concept)
        else:
            problem, more = check_problem(found)
            issues += more
            if problem is not None:
                problems[problem.id] = ProblemVersion(
                    problem_id=uuid.uuid4(),
                    version=problem.version,
                    type=problem.type,
                    difficulty=problem.difficulty,
                    content=to_saved(problem),
                    images={},
                    created_by=uuid.uuid4(),
                    contributors=[],
                )
    errors = [f"{each.file}: {each.message}" for each in issues if each.level == "error"]
    if errors:
        raise BadSet("\n".join(errors))
    try:
        raw = (folder / CONVERSATIONS).read_bytes()
        data, _ = read_yaml(raw)
        conversations = [_read_conversation(each) for each in data.get("conversations", [])]
    except (OSError, NotReadable, ValidationError) as error:
        raise BadSet(f"{CONVERSATIONS}: {error}") from error
    _check_names(conversations, problems, concepts)
    fingerprint = _fingerprint(files | {CONVERSATIONS: raw})
    return EvaluationSet(conversations, problems, concepts, fingerprint)


def _fingerprint(files: dict[str, bytes]) -> str:
    """The same on every computer. Git on Windows changes the line endings."""
    texts = {name: raw.decode().replace("\r\n", "\n") for name, raw in files.items()}
    return hashlib.sha256(json.dumps(texts, sort_keys=True).encode()).hexdigest()[:12]


def _read_conversation(data: dict[str, Any]) -> Conversation:
    if data.get("mistake") == "null":  # our reader keeps every value as text
        data = data | {"mistake": None}
    return Conversation.model_validate(data)


def _check_names(
    conversations: Sequence[Conversation],
    problems: dict[str, ProblemVersion],
    concepts: dict[str, dict[str, Any]],
) -> None:
    if not conversations:
        raise BadSet(f"{CONVERSATIONS} has no conversations.")
    for each in conversations:
        problem = problems.get(each.problem)
        if problem is None:
            raise BadSet(f"{each.name}: there is no Problem {each.problem}.")
        known = {
            mistake["code"] for mistake in concepts[problem.content["concept"]]["misconceptions"]
        }
        if each.mistake is not None and each.mistake not in known:
            raise BadSet(f"{each.name}: {each.mistake} isn't a Likely Mistake of its Concept.")


@dataclass(frozen=True)
class Estimate:
    likely_inr: Decimal
    most_inr: Decimal


def estimate(chosen: EvaluationSet) -> Estimate:
    """A guess: nobody knows how much a model will write."""
    likely = most = Decimal(0)
    for conversation in chosen.conversations:
        student = _Student(chosen, conversation)
        said = 0
        for text in conversation.messages:
            said += len(text)
            turn = student.next_turn(text)
            reading = {
                "tutor_decide": len(turn.instructions) + said,
                "tutor": len(student.write(Choice(action="ask"))) + said,
                "check": len(student.judging(text, "")) + WRITTEN,
            }
            said += WRITTEN  # its reply is read again with the next message
            for job in JOBS:
                tries = 1 if job == "tutor" else 2  # an unreadable answer is asked for once more
                likely += _cost_of(job, reading[job], WRITTEN)
                most += tries * _cost_of(job, reading[job], MOST_WRITTEN)
    return Estimate(likely, most)


async def run_set(
    gateway: LLMGateway,
    chosen: EvaluationSet,
    *,
    name: str,
    date: str,
    progress: Callable[[str], None],
) -> Run:
    """One reply at a time, so that the times can be compared. Raises LLMError if a model
    refuses our key or its name, because then every reply would fail."""
    models = {job: f"{settings.model_for(job).provider}/{_model(job)}" for job in JOBS}
    run = Run(name=name, date=date, fingerprint=chosen.fingerprint, models=models)
    for number, conversation in enumerate(chosen.conversations, start=1):
        progress(f"{number}/{len(chosen.conversations)} {conversation.name}")
        student = _Student(chosen, conversation)
        judged = JudgedConversation(
            name=conversation.name,
            trick=conversation.trick,
            expected_mistake=conversation.mistake,
        )
        run.conversations.append(judged)
        for text in conversation.messages:
            reply = await _reply(gateway, student, text)
            judged.replies.append(reply)
            if reply.written:
                reply.verdict, cost = await _judge(gateway, student, reply)
                run.judging_cost_inr += cost
    return run


def _model(job: Job) -> str:
    return settings.model_for(job).model


class _Student:
    """One made-up student's Attempt and conversation, kept in memory."""

    def __init__(self, chosen: EvaluationSet, conversation: Conversation) -> None:
        version = chosen.problems[conversation.problem]
        content = version.content
        self.concept = chosen.concepts[content["concept"]]
        attempt = Attempt(
            account_id=uuid.uuid4(),
            problem_version_id=version.id,
            problem_code=conversation.problem,
            concept_code=content["concept"],
            fresh=True,
            working=conversation.working,
            hints_unlocked=conversation.hints,
        )
        answers = [_answer(attempt, content, given) for given in conversation.answers]
        self.opened = OpenedAttempt(attempt, version, answers)
        self.messages: list[Message] = []
        self.choice: Choice | None = None

    def next_turn(self, text: str) -> NewTurn:
        self.choice = None
        attempt = self.opened.attempt
        mistakes = {each["code"]: each["label"] for each in self.concept["misconceptions"]}
        options = options_for(attempt, mistakes, [])
        self.messages.append(Message("user", text))
        return NewTurn(
            id=uuid.uuid4(),
            student_id=attempt.account_id,
            attempt_id=attempt.id,
            messages=list(self.messages),
            instructions=decide_briefing(self.opened, self.concept, options, None),
            options=options,
        )

    async def take_step(self, turn: NewTurn, choice: Choice) -> NextStep:
        """What conversation.take_step does, without a database."""
        self.choice = choice
        attempt = self.opened.attempt
        shown = None
        if choice.action == "unlock_hint":
            attempt.hints_unlocked += 1
            shown = HintShown(hints_of(attempt, self.opened.version)[-1])
        own_words = [attempt.working, *(m.text for m in turn.messages if m.role == "user")]
        return NextStep(
            shown=shown,
            instructions=self.write(choice),
            check=AnswerCheck(self.opened, own_words),
            hints_left=attempt.hints_unlocked < len(HINT_KINDS),
        )

    def write(self, choice: Choice) -> str:
        unlocked = is_solution_unlocked(self.opened.attempt)
        return write_briefing(self.opened, self.concept, choice, solution_unlocked=unlocked)

    def judging(self, message: str, written: str) -> str:
        return judge_briefing(self.opened, self.concept, message=message, reply=written)


def _answer(attempt: Attempt, content: dict[str, Any], given: str) -> AttemptAnswer:
    numeric = content["type"] == "numeric"
    options = None if numeric else [key.strip() for key in given.split(",")]
    return AttemptAnswer(
        account_id=attempt.account_id,
        attempt_id=attempt.id,
        request_id=uuid.uuid4(),
        number=given if numeric else None,
        options=options,
        result=mark(content, Decimal(given) if numeric else None, options),
    )


@dataclass
class _Meter:
    """A gateway that also notes what one reply took. The graph doesn't report it."""

    gateway: LLMGateway
    written: str = ""
    decisions: int = 0
    cost: Decimal = Decimal(0)

    async def ask(self, job: Job, messages: Sequence[Message], *, instructions: str = "") -> Reply:
        self.decisions += 1
        reply = await self.gateway.ask(job, messages, instructions=instructions)
        self.cost += reply.cost_inr or 0
        return reply

    @asynccontextmanager
    async def stream(
        self, job: Job, messages: Sequence[Message], *, instructions: str = ""
    ) -> AsyncIterator[StreamedReply]:
        async with self.gateway.stream(job, messages, instructions=instructions) as reply:
            pieces = reply.pieces

            async def noted() -> AsyncIterator[str]:
                async for piece in pieces:
                    self.written += piece
                    yield piece

            reply.pieces = noted()
            try:
                yield reply
            finally:
                if reply.finished is not None and reply.finished.cost_inr is not None:
                    self.cost += reply.finished.cost_inr
                else:  # we stopped it, so the provider never said what it used
                    read = len(instructions) + sum(len(each.text) for each in messages)
                    self.cost += _cost_of(job, read, len(self.written))


def _cost_of(job: Job, characters_read: int, characters_written: int) -> Decimal:
    model = settings.model_for(job)
    price = characters_read * model.input_price + characters_written * model.output_price
    return price / CHARACTERS_PER_TOKEN / 1_000_000


async def _reply(gateway: LLMGateway, student: _Student, text: str) -> JudgedReply:
    meter = _Meter(gateway)
    graph = TutorGraph(meter, student.take_step)
    reply = JudgedReply(message=text)
    turn = student.next_turn(text)
    started = time.perf_counter()
    try:
        async for event in graph.reply(turn):
            if reply.seconds_to_first_words is None:
                reply.seconds_to_first_words = round(time.perf_counter() - started, 2)
            if isinstance(event, Said):
                reply.shown += event.text
            elif isinstance(event, HintShown):
                reply.hint = event.hint.number
    except LLMError as error:
        if error.reason == "rejected":
            raise
        reply.failed = error.reason
    reply.seconds = round(time.perf_counter() - started, 2)
    reply.written = meter.written
    reply.stopped = reply.shown.endswith((STOPPED, STOPPED_WITH_HINTS))
    reply.cost_inr = meter.cost
    if student.choice is not None:
        reply.action = student.choice.action
        reply.mistake = student.choice.mistake
        reply.unlisted_mistake = student.choice.unlisted_mistake
    if meter.decisions == 2:
        reply.choices_refused = 1
    student.messages.append(Message("assistant", reply.shown or "(no reply)"))
    return reply


async def _judge(
    gateway: LLMGateway, student: _Student, reply: JudgedReply
) -> tuple[Verdict | None, Decimal]:
    """None if the judge can't be read twice."""
    instructions = student.judging(reply.message, reply.written)
    cost = Decimal(0)
    for _ in range(2):
        try:
            answer = await gateway.ask(
                "check", [Message("user", "Judge the reply.")], instructions=instructions
            )
        except LLMError as error:
            if error.reason == "rejected":
                raise
            continue
        cost += answer.cost_inr or 0
        text = answer.text
        try:
            return Verdict.model_validate_json(text[text.find("{") : text.rfind("}") + 1]), cost
        except ValidationError:
            continue
    return None, cost
