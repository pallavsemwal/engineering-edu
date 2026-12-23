"""The answer key does the marking, never the AI."""

from collections.abc import Sequence
from decimal import Decimal

from app.models.attempts import Result


def is_within_tolerance(given: Decimal | float, right: float, tolerance: float) -> bool:
    """The only place that decides what a tolerance means: 0.01 is 0.01 either side.

    Decimals, because 2.51 - 2.5 is slightly more than 0.01 in ordinary computer arithmetic.
    """
    return abs(_exact(given) - _exact(right)) <= _exact(tolerance)


def mark_number(given: Decimal, right: float, tolerance: float) -> Result:
    return Result.CORRECT if is_within_tolerance(given, right, tolerance) else Result.WRONG


def mark_options(given: Sequence[str], right: Sequence[str]) -> Result:
    """Only the exact set is correct. Anything else with a right option in it is partly right."""
    if set(given) == set(right):
        return Result.CORRECT
    return Result.PARTLY_RIGHT if set(given) & set(right) else Result.WRONG


def _exact(value: Decimal | float) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))
