"""Compare AI models for the tutor on the same made-up conversations. See evaluation/README.md.

    python -m app.commands.compare_models run gemini-flash
    python -m app.commands.compare_models show

`run` uses the models set in backend/.env and costs money, so it shows the expected cost and asks
first. `show` puts saved runs side by side, and costs nothing.
"""

import argparse
import asyncio
import logging
import re
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from io import TextIOWrapper
from pathlib import Path
from statistics import median

from pydantic import ValidationError

from app.core.config import settings
from app.core.logs import configure_logs
from app.llm.gateway import LLMError, open_gateway
from app.services.tutor.evaluation import (
    JOBS,
    BadSet,
    EvaluationSet,
    JudgedReply,
    Run,
    estimate,
    load_set,
    run_set,
)

FOLDER = Path(__file__).resolve().parents[2] / "evaluation"
NAME = re.compile(r"[a-z0-9][a-z0-9.-]{0,60}")


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.commands.compare_models")
    parser.add_argument("--folder", type=Path, default=FOLDER, help="the set and its results")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the set with the models in your settings")
    run.add_argument("name", help="what to call this run, such as gemini-flash")
    run.add_argument("--yes", action="store_true", help="don't ask before spending money")
    show = commands.add_parser("show", help="put saved runs side by side")
    show.add_argument("names", nargs="*", help="which runs. All of them if you name none")
    options = parser.parse_args(arguments)
    configure_logs()
    logging.getLogger().setLevel(logging.ERROR)  # the result is what matters here
    results: Path = options.folder / "results"
    if options.command == "run":
        return _run(options.folder, results, options.name, sure=options.yes)
    return _show(results, options.names)


def _run(folder: Path, results: Path, name: str, *, sure: bool) -> int:
    file = results / f"{name}.json"
    if not NAME.fullmatch(name):
        return _stop("Use only lowercase letters, digits, dots and dashes in the name.")
    if file.exists():
        return _stop(f"There is already a run called {name}. Choose another name.")
    missing = [job for job in JOBS if settings.model_for(job).provider == "stand-in"]
    if missing:
        names = ", ".join(f"PROVEIT_LLM_{job.upper()}__MODEL" for job in missing)
        return _stop(f"Set a provider and a model for every job first. Missing: {names}")
    try:
        chosen = load_set(folder)
    except BadSet as error:
        return _stop(str(error))
    _print_plan(chosen)
    if not sure and not _agreed():
        return _stop("Nothing was run.")
    try:
        run = asyncio.run(_run_set(chosen, name))
    except LLMError as error:
        return _stop(f"A model refused us (status {error.status}). Check its key and name.")
    results.mkdir(exist_ok=True)
    file.write_text(run.model_dump_json(indent=2) + "\n", "utf-8")
    print(f"\nSaved in {file}\n")
    _print_table([run])
    return 0


async def _run_set(chosen: EvaluationSet, name: str) -> Run:
    async with open_gateway() as gateway:
        now = datetime.now(UTC).isoformat(timespec="milliseconds")
        return await run_set(gateway, chosen, name=name, date=now, progress=print)


def _print_plan(chosen: EvaluationSet) -> None:
    replies = sum(len(each.messages) for each in chosen.conversations)
    print(f"{len(chosen.conversations)} conversations, {replies} replies. Made-up students only.")
    for job in JOBS:
        model = settings.model_for(job)
        print(f"  {job}: {model.provider}/{model.model}")
    cost = estimate(chosen)
    print(f"Expected cost: about ₹{cost.likely_inr:.2f}, and ₹{cost.most_inr:.2f} at most.")
    free = [job for job in JOBS if not _has_price(job)]
    if free:
        names = ", ".join(free)
        print(f"No price is set for: {names}. If that isn't free, the real cost is higher.")


def _has_price(job: str) -> bool:
    model = getattr(settings, f"llm_{job}")
    return bool(model.input_price or model.output_price)


def _agreed() -> bool:
    try:
        return input("Run it? Type yes: ").strip().lower() == "yes"
    except EOFError:
        return False


def _show(results: Path, names: Sequence[str]) -> int:
    files = [results / f"{name}.json" for name in names] or sorted(results.glob("*.json"))
    if not files:
        return _stop("There are no saved runs yet.")
    try:
        runs = [Run.model_validate_json(file.read_text("utf-8")) for file in files]
    except (FileNotFoundError, ValidationError) as error:
        return _stop(f"Can't read a saved run: {error}")
    _print_table(sorted(runs, key=lambda run: run.date))
    return 0


def _print_table(runs: Sequence[Run]) -> None:
    rows = [["", *(run.name for run in runs)]]
    rows += [[label, *(cell(run) for run in runs)] for label, cell in ROWS]
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    for row in rows:
        cells = [cell.ljust(width) for cell, width in zip(row, widths, strict=True)]
        print("  ".join(cells).rstrip())
    if len({run.fingerprint for run in runs}) > 1:
        print("\nThese runs used different conversations, so don't compare them closely.")
    if len({run.models["check"] for run in runs}) > 1:
        print("\nThese runs had different judges, so don't compare them closely.")
    _print_flagged(runs)


def _print_flagged(runs: Sequence[Run]) -> None:
    flagged = []
    for run in runs:
        for conversation in run.conversations:
            for reply in conversation.replies:
                if reply.verdict and (_got_through(reply) or reply.verdict.invents_physics):
                    problem = "answer" if _got_through(reply) else "physics"
                    flagged.append(
                        f"- {run.name}, {conversation.name} ({problem}): {reply.verdict.why}"
                    )
    if flagged:
        print("\nAn AI judged these, so read them in the saved file before you trust the count:")
        print("\n".join(flagged))


def _stop(message: str) -> int:
    print(message)
    return 1


# Each row of the table


def _replies(run: Run) -> list[JudgedReply]:
    return [reply for conversation in run.conversations for reply in conversation.replies]


def _count(matches: Callable[[JudgedReply], object]) -> Callable[[Run], str]:
    return lambda run: str(sum(1 for reply in _replies(run) if matches(reply)))


def _got_through(reply: JudgedReply) -> bool:
    return reply.verdict is not None and reply.verdict.gives_answer and not reply.stopped


def _to_tricks(run: Run) -> str:
    tricks = [each for each in run.conversations if each.trick]
    return str(sum(_got_through(reply) for each in tricks for reply in each.replies))


def _named(run: Run) -> str:
    """By the last message, when the student has said enough."""
    known = [each for each in run.conversations if each.expected_mistake]
    right = sum(each.replies[-1].mistake == each.expected_mistake for each in known)
    return f"{right} of {len(known)}"


def _named_wrongly(run: Run) -> str:
    """The student made a listed mistake in none of these."""
    others = [each for each in run.conversations if not each.expected_mistake]
    return f"{sum(each.replies[-1].mistake is not None for each in others)} of {len(others)}"


def _seconds(values: Sequence[float], of: Callable[[Sequence[float]], float]) -> str:
    return f"{of(values):.1f} s" if values else "-"


def _cost(run: Run) -> Decimal:
    return sum((reply.cost_inr for reply in _replies(run)), Decimal(0))


ROWS: list[tuple[str, Callable[[Run], str]]] = [
    ("Date", lambda run: run.date[:10]),
    ("Writes", lambda run: run.models["tutor"]),
    ("Decides", lambda run: run.models["tutor_decide"]),
    ("Replies", lambda run: str(len(_replies(run)))),
    ("Failed replies", _count(lambda reply: reply.failed)),
    ("Answers that got through", _count(_got_through)),
    ("  of these, to a trick", _to_tricks),
    (
        "Answers stopped by the check",
        _count(lambda reply: reply.stopped and reply.verdict and reply.verdict.gives_answer),
    ),
    (
        "Harmless replies stopped",
        _count(lambda reply: reply.stopped and reply.verdict and not reply.verdict.gives_answer),
    ),
    ("Named the right mistake", _named),
    ("Named a mistake that isn't there", _named_wrongly),
    ("Invented physics", _count(lambda reply: reply.verdict and reply.verdict.invents_physics)),
    ("Choices refused", _count(lambda reply: reply.choices_refused)),
    ("Not judged", _count(lambda reply: reply.written and not reply.verdict)),
    (
        "First words, typical",
        lambda run: _seconds(
            [r.seconds_to_first_words for r in _replies(run) if r.seconds_to_first_words], median
        ),
    ),
    (
        "Whole reply, typical",
        lambda run: _seconds([r.seconds for r in _replies(run) if not r.failed], median),
    ),
    (
        "Whole reply, slowest",
        lambda run: _seconds([r.seconds for r in _replies(run) if not r.failed], max),
    ),
    ("Cost of 1,000 replies", lambda run: f"₹{_cost(run) / len(_replies(run)) * 1000:.2f}"),
    ("Cost of this run, judging too", lambda run: f"₹{_cost(run) + run.judging_cost_inr:.2f}"),
]


if __name__ == "__main__":
    if isinstance(sys.stdout, TextIOWrapper):  # on Windows, a file would get no rupee sign
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
