from datetime import date

import pytest

from app.models.accounts import Account
from app.services import accounts


@pytest.mark.parametrize(
    ("today", "born", "adult"),
    [
        (date(2026, 12, 17), date(2008, 12, 17), True),
        (date(2026, 12, 17), date(2008, 12, 18), False),
        # Born on 29 February: an adult from 1 March in a year without that day.
        (date(2026, 2, 28), date(2008, 2, 29), False),
        (date(2026, 3, 1), date(2008, 2, 29), True),
        # Today is 29 February, which didn't exist 18 years ago.
        (date(2028, 2, 29), date(2010, 2, 28), True),
        (date(2028, 2, 29), date(2010, 3, 1), False),
    ],
)
def test_who_is_an_adult(
    monkeypatch: pytest.MonkeyPatch, today: date, born: date, adult: bool
) -> None:
    monkeypatch.setattr(accounts, "today_in_india", lambda: today)
    account = Account(google_id="g", email="a@example.com", name="A", date_of_birth=born)
    assert accounts.is_adult(account) is adult
