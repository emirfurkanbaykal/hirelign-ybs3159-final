"""Web W1 (three separate consent boxes) and the forbidden-words scan of the F1 copy."""

import re
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
FORBIDDEN = ("başvur", "kesinlikle", "mükemmel", "devrim")
F1_KEY = re.compile(r"^\s*(?:\w+:\s*)?(consent|evidence|vault)\w*\s*:", re.IGNORECASE)


def _read(*parts: str) -> str:
    return (WEB_DIR.joinpath(*parts)).read_text("utf-8")


def test_consent_screen_has_three_separate_boxes() -> None:
    app = _read("js", "app.js")
    api = _read("js", "api.js")
    view = app[app.index("function consentView()") : app.index("const when = (iso)")]

    assert view.count('type: "checkbox"') == 3
    assert "!(main.checked && abroad.checked)" in view
    # the notice (fed by GET /api/v1/legal) opens from the consent screen
    assert 'id: "kvkk-link"' in view and "kvkkOpen: true" in view
    # the marketing box is separate, optional, unchecked by default and does not gate the button
    assert "marketing" in view and "marketing.checked" in view
    assert "checked: true" not in view and "checked = true" not in view
    assert "marketing.checked)" not in view.split("sync = ")[1].split(";")[0]
    # the real box values travel, never a constant true
    assert "explicitConsent: main.checked" in view
    assert "abroadTransfer: abroad.checked" in view
    assert "marketingOptIn: marketing.checked" in view
    body = api[api.index("accept:") :].split("\n")[0]
    for field in ("explicit_consent", "abroad_transfer", "marketing_opt_in", "policy_version"):
        assert field in body
    assert not re.search(r"(explicit_consent|abroad_transfer):\s*true", body)
    texts = _read("js", "i18n.js")
    assert texts.count("consentCheckMarketing:") == 2


def test_f1_copy_has_no_forbidden_words() -> None:
    texts = _read("js", "i18n.js")
    offenders = [
        line.strip()[:60]
        for line in texts.splitlines()
        if F1_KEY.match(line) and any(word in line.lower() for word in FORBIDDEN)
    ]
    assert offenders == []
    for name in (("js", "app.js"), ("index.html",)):
        source = _read(*name)
        assert not any(w in source.lower() for w in ("kesinlikle", "mükemmel", "devrim"))


def test_consent_screen_keeps_state_guards_double_click_and_is_accessible() -> None:
    app = _read("js", "app.js")
    view = app[app.index("function consentView()") : app.index("const when = (iso)")]
    accept = app[app.index("async function doAccept") : app.index("// --- the CV:")]

    assert "state.boxes" in view and "checked: state.boxes" in view
    assert "if (state.busy) return" in accept
    assert 'state.busy === "consent"' in view  # the button is passive while the request runs
    assert "fieldset" in view and "legend" in view and "aria-required" in view
    assert "lastFocusId" in app and ".focus()" in app[app.index("function renderNotice") :]


def test_withdrawal_wipes_cv_memory_with_the_same_set_as_sign_out() -> None:
    app = _read("js", "app.js")
    sign_out = app[app.index("function signOut") : app.index("function endSession")]
    withdraw = app[app.index("async function doWithdraw") : app.index("function consentCard")]

    assert "blankWork()" in sign_out and "...blankWork()" in withdraw
    wipe = app[app.index("function blankWork") : app.index("const api = createApi")]
    for key in ("cv:", "draft:", "skillCv:", "record:", "detail:", "paste:", "outcome:", "iv:"):
        assert key in wipe


def test_nothing_of_the_evidence_bank_is_left() -> None:
    assert not (WEB_DIR / "js" / "evidence.js").exists()
    for path in (*(WEB_DIR / "js").glob("*.js"), WEB_DIR / "css" / "app.css"):
        source = path.read_text("utf-8")
        assert "/api/v1/evidence" not in source and "evidence_not_found" not in source, path.name
        assert ".ev-" not in source, path.name
