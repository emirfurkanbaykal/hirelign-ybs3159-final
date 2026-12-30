"""Password hashing: bcrypt used directly, in worker threads, its limits respected."""

import logging
import re
import threading
import time
from typing import get_type_hints

import anyio
import pytest

from app.core.security import MAX_PASSWORD_BYTES, PasswordHasher, PasswordTooLongError
from app.schemas.accounts import BCRYPT_HASH

pytestmark = pytest.mark.anyio

HASHER = PasswordHasher(rounds=4)  # the cheapest: the tests hash by the hundred
PASSWORD = "correct horse battery staple"


# === the hash =======================================================================


def test_a_hash_is_a_bcrypt_hash_of_60_characters() -> None:
    hashed = HASHER.hash(PASSWORD)

    assert re.fullmatch(BCRYPT_HASH, hashed) and len(hashed) == 60 and hashed.startswith("$2b$04$")


def test_the_password_is_not_in_its_hash() -> None:
    assert PASSWORD not in HASHER.hash(PASSWORD) and "horse" not in HASHER.hash(PASSWORD)


@pytest.mark.parametrize("rounds", [4, 5, 6])
def test_the_work_of_the_hash_is_the_configured_one(rounds: int) -> None:
    assert PasswordHasher(rounds).hash(PASSWORD).startswith(f"$2b${rounds:02d}$")


def test_the_same_password_never_gives_the_same_hash() -> None:
    assert len({HASHER.hash(PASSWORD) for _ in range(5)}) == 5  # each has a salt of its own


def test_more_rounds_really_cost_more_time() -> None:
    def best(rounds: int) -> float:
        hasher = PasswordHasher(rounds)
        times = []
        for _ in range(3):
            started = time.perf_counter()
            hasher.hash(PASSWORD)
            times.append(time.perf_counter() - started)
        return min(times)

    assert best(10) > best(4) * 8  # each round doubles the work: 64 times in theory


@pytest.mark.parametrize("rounds", [-1, 0, 3, 32, 100])
def test_a_cost_outside_what_bcrypt_allows_is_refused(rounds: int) -> None:
    with pytest.raises(ValueError, match="rounds"):
        PasswordHasher(rounds)


# === checking a password ============================================================


def test_the_right_password_matches_and_a_wrong_one_does_not() -> None:
    hashed = HASHER.hash(PASSWORD)

    assert HASHER.verify(PASSWORD, hashed) is True
    for wrong in ("", PASSWORD + " ", " " + PASSWORD, PASSWORD.upper(), PASSWORD[:-1], "x"):
        assert HASHER.verify(wrong, hashed) is False, repr(wrong)


@pytest.mark.parametrize(
    "password",
    [
        "Türkçe: ğüşıöç ĞÜŞİÖÇ parola",
        "İstanbul'da şifre 123456",
        "日本語のパスワードです",
        "emoji 🔐🔑 password!",
        "  leading and trailing  ",
        "tab\there",
    ],
)
def test_any_text_can_be_a_password(password: str) -> None:
    hashed = HASHER.hash(password)

    assert (
        HASHER.verify(password, hashed) is True and HASHER.verify(password + "x", hashed) is False
    )


def test_the_same_text_typed_on_two_systems_is_the_same_password() -> None:
    composed, decomposed = "pa\u00fcsswörd-1234", "pau\u0308sswo\u0308rd-1234"
    assert composed.encode() != decomposed.encode()  # different bytes, the same letters

    assert HASHER.verify(decomposed, HASHER.hash(composed)) is True


def test_a_wide_letter_and_a_plain_one_are_one_password_after_normalization() -> None:
    assert HASHER.verify("ｐａｓｓｗｏｒｄ-1234", HASHER.hash("password-1234")) is True


def test_the_turkish_dotted_and_dotless_i_stay_different() -> None:
    hashed = HASHER.hash("ışık-İstanbul-1234")

    assert HASHER.verify("isik-Istanbul-1234", hashed) is False
    assert HASHER.verify("ışık-İstanbul-1234", hashed) is True


# === the limit of bcrypt: 72 bytes, refused and never cut ===========================


def test_a_password_of_72_bytes_is_the_longest_that_can_be_used() -> None:
    longest = "a" * MAX_PASSWORD_BYTES

    assert HASHER.verify(longest, HASHER.hash(longest)) is True


def test_a_password_of_73_bytes_is_refused_not_truncated() -> None:
    with pytest.raises(PasswordTooLongError, match="72"):
        HASHER.hash("a" * 73)


def test_the_limit_counts_bytes_not_letters() -> None:
    assert HASHER.verify("ü" * 36, HASHER.hash("ü" * 36)) is True  # 72 bytes
    with pytest.raises(PasswordTooLongError):
        HASHER.hash("ü" * 37)  # 74 bytes


def test_checking_a_password_that_is_too_long_is_a_no_not_an_error() -> None:
    assert HASHER.verify("a" * 5000, HASHER.hash("a" * 72)) is False


def test_the_end_of_a_long_password_is_not_silently_ignored() -> None:
    """bcrypt used to read 72 bytes only, so two long passwords that agreed there were equal."""
    hashed = HASHER.hash("a" * 72)

    assert HASHER.verify("a" * 72 + "different tail", hashed) is False


# === a stored hash that is not one ==================================================


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "not a hash",
        "$2b$",
        "$2b$12$short",
        "x" * 500,
        "$1$salt$abcdefghijklmnopqrstuv",
        "şifre",
    ],
)
def test_a_stored_value_that_is_not_a_bcrypt_hash_is_a_no_not_an_error(stored: str) -> None:
    assert HASHER.verify(PASSWORD, stored) is False


def test_a_hash_made_with_less_work_than_today_is_to_be_replaced() -> None:
    old = PasswordHasher(4).hash(PASSWORD)

    assert PasswordHasher(6).needs_rehash(old) is True
    assert PasswordHasher(4).needs_rehash(old) is False
    assert PasswordHasher(3 + 1).needs_rehash(PasswordHasher(8).hash(PASSWORD)) is False


@pytest.mark.parametrize("stored", ["", "garbage", "$2b$", "$2b$xx$abc"])
def test_a_hash_that_cannot_be_read_is_to_be_replaced(stored: str) -> None:
    assert HASHER.needs_rehash(stored) is True


# === off the event loop =============================================================


class RecordingHasher(PasswordHasher):
    def __init__(self, rounds: int, delay: float = 0.0, max_concurrent: int = 4) -> None:
        super().__init__(rounds, max_concurrent=max_concurrent)
        self.threads: list[threading.Thread] = []
        self.active = 0
        self.peak = 0
        self.calls = 0
        self._delay = delay
        self._lock = threading.Lock()

    def hash(self, password: str) -> str:
        with self._lock:
            self.threads.append(threading.current_thread())
            self.active += 1
            self.peak = max(self.peak, self.active)
            self.calls += 1
        try:
            time.sleep(self._delay)
            return super().hash(password)
        finally:
            with self._lock:
                self.active -= 1


async def test_hashing_runs_in_a_worker_thread() -> None:
    hasher = RecordingHasher(4)

    await hasher.hash_async(PASSWORD)

    assert hasher.threads and threading.current_thread() not in hasher.threads


async def test_the_event_loop_keeps_running_while_a_real_hash_is_made() -> None:
    hasher = PasswordHasher(12)  # the real cost: about a quarter of a second
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await anyio.sleep(0.01)
            ticks += 1

    async with anyio.create_task_group() as group:
        group.start_soon(ticker)
        started = time.perf_counter()
        await hasher.hash_async(PASSWORD)
        took = time.perf_counter() - started
        group.cancel_scope.cancel()

    assert took > 0.05 and ticks >= 8  # a long hash, and the loop kept ticking


async def test_the_same_hash_done_on_the_loop_would_have_blocked_it() -> None:
    """The control of the test above."""
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await anyio.sleep(0.01)
            ticks += 1

    async with anyio.create_task_group() as group:
        group.start_soon(ticker)
        await anyio.sleep(0)
        PasswordHasher(12).hash(PASSWORD)  # inline: blocks the loop
        group.cancel_scope.cancel()

    assert ticks <= 2


@pytest.mark.parametrize("limit", [1, 2, 3])
async def test_only_so_many_hashes_run_at_once_so_a_burst_cannot_take_every_thread(
    limit: int,
) -> None:
    hasher = RecordingHasher(4, delay=0.1, max_concurrent=limit)

    async with anyio.create_task_group() as group:
        for _ in range(8):
            group.start_soon(hasher.hash_async, PASSWORD)

    assert hasher.calls == 8 and hasher.peak == limit


# === a login for a user that does not exist =========================================


async def test_checking_against_nothing_does_the_work_of_a_real_check() -> None:
    checked: list[str] = []

    class Spy(RecordingHasher):
        def verify(self, password: str, password_hash: str) -> bool:
            checked.append(password_hash)
            return super().verify(password, password_hash)

    hasher = Spy(4)

    await hasher.verify_unknown("whatever")

    assert len(checked) == 1 and re.fullmatch(BCRYPT_HASH, checked[0])  # a real bcrypt check


async def test_the_dummy_hash_is_made_once_and_has_the_configured_cost() -> None:
    hasher = RecordingHasher(5)

    for _ in range(3):
        await hasher.verify_unknown("x")

    assert hasher.calls == 1  # made once, then only checked against


async def test_the_check_against_nothing_gives_no_answer_to_its_caller() -> None:
    """It returns nothing: even the one password that matches the dummy tells the caller nothing."""
    assert get_type_hints(PasswordHasher.verify_unknown)["return"] is type(None)
    await PasswordHasher(4).verify_unknown("a password nobody has")


# === nothing is logged ==============================================================


async def test_no_password_and_no_hash_reaches_a_log_line(caplog: pytest.LogCaptureFixture) -> None:
    secret = "Unique-Password-Marker-7421"
    with caplog.at_level(logging.DEBUG):
        hashed = await HASHER.hash_async(secret)
        await HASHER.verify_async(secret, hashed)
        await HASHER.verify_async("wrong", hashed)
        await HASHER.verify_unknown(secret)

    assert secret not in caplog.text and hashed not in caplog.text
