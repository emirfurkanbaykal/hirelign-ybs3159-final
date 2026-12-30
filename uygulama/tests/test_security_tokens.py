"""Access tokens: made, checked, and refused when they are anything but genuine and current."""

import base64
import json
import uuid
import warnings
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from pydantic import SecretStr

from app.core.security import (
    LEEWAY_SECONDS,
    MAX_TOKEN_CHARS,
    InvalidTokenError,
    TokenConfig,
    TokenManager,
)

KEY = "k3Jx9Qm2Lp7Vn4Rt8Yb1Cw6Hd5Sg0Fa-zXcVbNm_QwErTyUiOpAsDfGhJkLzXcVZ"  # 64 characters
OTHER_KEY = "Zx8Wq3Er7Ty1Ui5Op9As2Df6Gh0Jk4Lz-MnBvCxQwErTyUiOpAsDfGhJkLzXcVbN"
assert len(KEY.encode()) == len(OTHER_KEY.encode()) == 64  # long enough for HS512
# A fixed id: a test name made from a random value differs from one worker to the next, and a
# parallel run (pytest -n) needs every worker to collect the same tests.
USER = uuid.UUID("5f4e49b6-e44c-43cd-95a6-57efa786a0c5")
T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=timezone.utc)


def config(**changes: object) -> TokenConfig:
    values: dict[str, object] = {
        "secret": SecretStr(KEY),
        "algorithm": "HS256",
        "expires_minutes": 30,
        "issuer": "cookiez-api",
        "audience": "cookiez-clients",
    }
    return TokenConfig(**(values | changes))  # type: ignore[arg-type]


def manager(at: datetime = T0, **changes: object) -> TokenManager:
    return TokenManager(config(**changes), clock=lambda: at)


def claims(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "sub": str(USER),
        "iat": int(T0.timestamp()),
        "exp": int((T0 + timedelta(minutes=30)).timestamp()),
        "iss": "cookiez-api",
        "aud": "cookiez-clients",
        "jti": "abc123",
        "typ": "access",
    }
    return base | changes


def forged(payload: dict[str, object], key: str = KEY, algorithm: str = "HS256") -> str:
    return jwt.encode(payload, key, algorithm=algorithm)


def reason_of(token: str, at: datetime = T0, **changes: object) -> str:
    with pytest.raises(InvalidTokenError) as error:
        manager(at, **changes).decode(token)
    return error.value.reason


# === made and read back =============================================================


def test_a_token_gives_back_the_account_it_was_made_for() -> None:
    issued = manager().create(USER)

    decoded = manager().decode(issued.token)

    assert decoded.subject == USER
    assert decoded.issued_at == T0 and decoded.expires_at == T0 + timedelta(minutes=30)


def test_a_token_says_how_long_it_lasts() -> None:
    issued = manager(expires_minutes=45).create(USER)

    assert issued.expires_in == 45 * 60 and issued.expires_at == T0 + timedelta(minutes=45)


def test_a_token_holds_an_opaque_id_and_times_and_nothing_personal() -> None:
    token = manager().create(USER).token

    payload = jwt.decode(token, options={"verify_signature": False})
    header = jwt.get_unverified_header(token)

    # "sst": when the session started (a time, nothing personal), so renewal has an end.
    assert set(payload) == {"sub", "iat", "exp", "iss", "aud", "jti", "typ", "sst"}
    assert payload["sub"] == str(USER) and payload["typ"] == "access"
    assert (payload["iss"], payload["aud"]) == ("cookiez-api", "cookiez-clients")
    assert header["alg"] == "HS256"


def test_every_token_has_an_id_of_its_own() -> None:
    ids = {
        jwt.decode(manager().create(USER).token, options={"verify_signature": False})["jti"]
        for _ in range(20)
    }

    assert len(ids) == 20


@pytest.mark.parametrize(("algorithm", "key_bytes"), [("HS256", 32), ("HS384", 48), ("HS512", 64)])
def test_every_allowed_algorithm_works_with_a_key_of_its_size_and_warns_of_nothing(
    algorithm: str, key_bytes: int
) -> None:
    key = (KEY * 2)[:key_bytes]
    tokens = manager(secret=SecretStr(key), algorithm=algorithm)

    with warnings.catch_warnings():
        warnings.simplefilter("error")  # PyJWT warns about a key that is too short for the hash
        assert tokens.decode(tokens.create(USER).token).subject == USER


def test_the_configuration_does_not_show_the_key() -> None:
    assert KEY not in repr(config()) and KEY not in str(config())


# === time ===========================================================================


def test_a_token_is_valid_until_it_expires() -> None:
    token = manager().create(USER).token

    for minutes in (0, 1, 15, 29):
        assert manager(T0 + timedelta(minutes=minutes)).decode(token).subject == USER


def test_a_token_that_has_expired_is_refused() -> None:
    token = manager().create(USER).token
    expiry = T0 + timedelta(minutes=30)

    assert reason_of(token, expiry + timedelta(seconds=LEEWAY_SECONDS)) == "expired"
    assert reason_of(token, expiry + timedelta(hours=5)) == "expired"
    assert reason_of(token, T0 + timedelta(days=400)) == "expired"


def test_two_clocks_a_few_seconds_apart_do_not_matter() -> None:
    token = manager().create(USER).token
    expiry = T0 + timedelta(minutes=30)

    assert manager(expiry + timedelta(seconds=LEEWAY_SECONDS - 1)).decode(token).subject == USER
    assert manager(T0 - timedelta(seconds=LEEWAY_SECONDS - 1)).decode(token).subject == USER


def test_a_token_from_the_future_is_refused() -> None:
    token = manager().create(USER).token

    assert reason_of(token, T0 - timedelta(seconds=LEEWAY_SECONDS + 5)) == "from_the_future"
    assert reason_of(token, T0 - timedelta(days=1)) == "from_the_future"


def test_a_token_that_expired_long_ago_is_refused_as_expired() -> None:
    old = forged(claims(exp=int(T0.timestamp()) - 3600, iat=int(T0.timestamp()) - 7200))

    assert reason_of(old) == "expired"


def test_a_token_that_expires_before_it_was_made_is_refused() -> None:
    """Both times are inside the leeway of the clock: only the order of the two is wrong."""
    now = int(T0.timestamp())

    assert reason_of(forged(claims(iat=now + 3, exp=now + 2))) == "bad_claims"


# === a forged token =================================================================


def test_a_token_signed_with_another_key_is_refused() -> None:
    assert reason_of(forged(claims(), key=OTHER_KEY)) == "bad_signature"


def test_a_token_whose_signature_was_changed_is_refused() -> None:
    header, payload, signature = manager().create(USER).token.split(".")
    flipped = signature[:-2] + ("A" if signature[-2] != "A" else "B") + signature[-1]

    assert reason_of(".".join((header, payload, flipped))) == "bad_signature"


def test_a_token_whose_content_was_changed_is_refused() -> None:
    header, payload, signature = manager().create(USER).token.split(".")
    stolen = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    stolen["sub"] = str(uuid.uuid4())  # someone else's account, with our old signature
    new_payload = base64.urlsafe_b64encode(json.dumps(stolen).encode()).rstrip(b"=").decode()

    assert reason_of(f"{header}.{new_payload}.{signature}") == "bad_signature"


def unsigned(payload: dict[str, object]) -> str:
    def part(value: dict[str, object]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'none', 'typ': 'JWT'})}.{part(payload)}."


def test_a_token_that_says_it_needs_no_signature_is_refused() -> None:
    assert reason_of(unsigned(claims())) in {"bad_algorithm", "malformed"}
    assert reason_of(unsigned(claims()) + "x") in {"bad_algorithm", "malformed", "bad_signature"}


@pytest.mark.parametrize("algorithm", ["HS384", "HS512"])
def test_a_token_in_another_algorithm_than_the_configured_one_is_refused(algorithm: str) -> None:
    key = (KEY * 2)[:64]  # long enough for every algorithm

    assert (
        reason_of(forged(claims(), key=key, algorithm=algorithm), secret=SecretStr(key))
        == "bad_algorithm"
    )


def test_a_token_made_for_a_longer_hash_is_not_accepted_by_a_shorter_one() -> None:
    assert reason_of(manager(algorithm="HS512").create(USER).token) == "bad_algorithm"


# === the claims =====================================================================


@pytest.mark.parametrize("missing", ["exp", "iat", "sub", "iss", "aud", "jti", "typ"])
def test_a_token_without_one_of_the_required_claims_is_refused(missing: str) -> None:
    payload = claims()
    del payload[missing]

    assert reason_of(forged(payload)) in {"bad_claims", "wrong_type"}


def test_a_token_for_another_audience_or_issuer_is_refused() -> None:
    assert reason_of(forged(claims(aud="another-service"))) == "bad_claims"
    assert reason_of(forged(claims(iss="somebody-else"))) == "bad_claims"
    assert reason_of(manager().create(USER).token, audience="other") == "bad_claims"
    assert reason_of(manager().create(USER).token, issuer="other") == "bad_claims"


@pytest.mark.parametrize("kind", ["refresh", "ACCESS", "", "id", 5, None])
def test_only_an_access_token_is_an_access_token(kind: object) -> None:
    assert reason_of(forged(claims(typ=kind))) in {"wrong_type", "bad_claims"}


@pytest.mark.parametrize(
    "subject", ["admin", "123", "", "not-a-uuid", str(USER) + "x", 5, None, ["a"]]
)
def test_the_subject_must_be_an_account_id(subject: object) -> None:
    assert reason_of(forged(claims(sub=subject))) in {"bad_claims", "malformed"}


@pytest.mark.parametrize("value", ["tomorrow", True, None, [1], {"a": 1}, "1e999"])
def test_a_time_that_is_not_a_number_is_refused(value: object) -> None:
    assert reason_of(forged(claims(exp=value))) in {"bad_claims", "malformed"}
    assert reason_of(forged(claims(iat=value))) in {"bad_claims", "malformed"}


# === what is not a token at all =====================================================


@pytest.mark.parametrize(
    "garbage",
    [
        "",
        " ",
        "abc",
        "a.b",
        "a.b.c",
        "...",
        "Bearer x",
        "ey.ey.ey",
        "ünlü.token.değil",
        "a b c",
        "x\ny.z.w",
    ],
)
def test_text_that_is_not_a_token_is_refused(garbage: str) -> None:
    assert reason_of(garbage) == "malformed"


def test_a_token_that_is_far_too_long_is_refused_before_it_is_parsed() -> None:
    assert reason_of("a" * (MAX_TOKEN_CHARS + 1)) == "malformed"
    assert reason_of(forged(claims(jti="j" * 5000))) == "malformed"


def test_the_reason_is_a_short_code_that_holds_neither_the_token_nor_the_key() -> None:
    token = forged(claims(), key=OTHER_KEY)

    with pytest.raises(InvalidTokenError) as error:
        manager().decode(token)

    for text in (str(error.value), repr(error.value), error.value.reason):
        assert token not in text and KEY not in text and OTHER_KEY not in text
    assert error.value.__cause__ is None and error.value.__suppress_context__
