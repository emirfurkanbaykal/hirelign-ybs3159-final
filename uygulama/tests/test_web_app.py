"""The web app (``web/``): served by the API server, installable (PWA), and its logic is tested."""

import json
import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.web import SITE_DIR, WEB_DIR, mount_site, mount_web

JS_FILES = [*sorted((WEB_DIR / "js").glob("*.js")), WEB_DIR / "sw.js", WEB_DIR / "sw-old.js"]


def _served(url: str) -> Path:
    """The file of the app behind an address of the panel."""
    assert url.startswith("/panel/"), url
    return WEB_DIR / url.removeprefix("/panel/")


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def test_the_panel_serves_the_app(client: TestClient) -> None:
    response = client.get("/panel/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert '<script type="module" src="/panel/js/app.js">' in response.text
    assert 'rel="manifest"' in response.text
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_the_api_keeps_its_paths(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/openapi.json").status_code == 200
    unknown = client.get("/api/v1/does-not-exist")
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "http_404"  # the API's own error body, not a page


def test_the_page_has_a_content_security_policy_that_allows_only_google_sign_in() -> None:
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', html)
    assert policy is not None
    text = policy.group(1)
    assert "default-src 'self'" in text and "object-src 'none'" in text
    # The one outside origin is Sign in with Google, and only its own paths (as Google documents
    # them): without them the button the person asked for could never load.
    google = "https://accounts.google.com/gsi/"
    directives = dict(part.strip().split(" ", 1) for part in text.split(";"))
    assert directives["script-src"] == f"'self' {google}client"
    assert directives["connect-src"] == f"'self' {google}"
    assert directives["frame-src"] == google
    assert directives["style-src"] == f"'self' 'unsafe-inline' {google}style"
    outside = {word for value in directives.values() for word in value.split() if "://" in word}
    assert outside <= {f"{google}client", google, f"{google}style"}


def test_the_manifest_makes_it_installable(client: TestClient) -> None:
    manifest = client.get("/panel/manifest.webmanifest").json()
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == manifest["scope"] == "/panel/"
    assert manifest["name"] == "Hirelign"
    sizes = {
        (icon["sizes"], icon["purpose"])
        for icon in manifest["icons"]
        if icon["type"] == "image/png"
    }
    assert {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= sizes
    for icon in manifest["icons"]:
        path = _served(icon["src"])
        assert path.is_file(), icon["src"]
        if icon["type"] == "image/png":
            width, height = (int(n) for n in icon["sizes"].split("x"))
            assert _png_size(path) == (width, height)


def test_the_service_worker_is_served_fresh_and_caches_no_api_call(client: TestClient) -> None:
    response = client.get("/panel/sw.js")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    assert "service-worker-allowed" not in response.headers  # its scope is its own folder
    code = response.text
    assert 'startsWith("/api/")' in code  # an answer, a CV or a posting is never cached
    shell = re.search(r"const SHELL = (\[.*?\]);", code, re.S)
    assert shell is not None
    for entry in json.loads(shell.group(1)):
        assert entry == "/panel/" or _served(entry).is_file(), entry
    kept = set(json.loads(shell.group(1)))
    for script in (WEB_DIR / "js").glob("*.js"):
        assert f"/panel/js/{script.name}" in kept, script.name  # else the app opens half offline


def test_the_old_worker_only_removes_itself(client: TestClient) -> None:
    code = client.get("/sw.js").text
    assert "unregister()" in code and "hirelign-shell-" in code
    assert '"fetch"' not in code and "hirelign-panel" not in code


def test_every_file_the_page_and_the_scripts_load_exists() -> None:
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for ref in re.findall(r'(?:href|src)="(/[^"]+)"', html):
        assert _served(ref).is_file(), ref
    for script in (WEB_DIR / "js").glob("*.js"):
        for ref in re.findall(r'from "\./([^"]+)"', script.read_text(encoding="utf-8")):
            assert (WEB_DIR / "js" / ref).is_file(), ref


def test_the_scripts_load_nothing_from_outside_and_never_write_markup() -> None:
    for script in JS_FILES:
        text = script.read_text(encoding="utf-8")
        outside = [u for u in re.findall(r"https?://[^\s\"'`)]+", text) if "w3.org" not in u]
        # Google's sign-in script, loaded only after the person chooses Google.
        # jobs.js holds plain links the person clicks ("same search on ..."): nothing is loaded.
        allowed = {
            "app.js": ["https://accounts.google.com/gsi/client"],
            "jobs.js": [
                "https://www.linkedin.com/jobs/search/?${params([[",
                "https://www.kariyer.net/is-ilanlari/${[slug(where",
                "https://tr.indeed.com/jobs?${params([[",
            ],
        }.get(script.name, [])
        assert outside == allowed, f"{script.name}: {outside}"
        for forbidden in (
            "innerHTML",
            "outerHTML",
            "document.write",
            "eval(",
            "insertAdjacentHTML",
        ):
            assert forbidden not in text, f"{script.name}: {forbidden}"


def test_the_app_never_keeps_a_cv_in_the_browser() -> None:
    """Only the token (this tab), the notice answer, the theme and the language: never a CV."""
    text = (WEB_DIR / "js" / "app.js").read_text(encoding="utf-8")
    keys = set(re.findall(r'(?:store|session)\.(?:get|set|remove)\("([^"]+)"', text))
    keys |= set(re.findall(r'savePref\("([^"]+)"', text))
    keys |= set(re.findall(r'"(hirelign\.[a-z]+)"', text))
    assert keys <= {
        "hirelign.lang",
        "hirelign.theme",
        "hirelign.token",
        "hirelign.intro",
        "hirelign.notice",
    }
    assert 'const NOTICE_KEY = "hirelign.notice"' in text
    assert text.count("localStorage") == 3  # only inside the store helper
    assert "indexedDB" not in text and "document.cookie" not in text


def test_the_theme_and_language_are_saved_only_after_accept() -> None:
    text = (WEB_DIR / "js" / "app.js").read_text(encoding="utf-8")
    assert 'const savePref = (key, value) => { if (noticeAnswer() === "all")' in text
    assert "PREF_KEYS.forEach((k) => store.remove(k))" in text  # "Necessary only" erases them


def test_both_languages_have_the_same_texts() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    script = (
        "import {TEXTS} from './js/i18n.js';"
        "const a=Object.keys(TEXTS.en).sort(), b=Object.keys(TEXTS.tr).sort();"
        "console.log(JSON.stringify({missingTr:a.filter(k=>!b.includes(k)),missingEn:b.filter(k=>!a.includes(k))}))"
    )
    done = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=WEB_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(done.stdout) == {"missingTr": [], "missingEn": []}


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_text_key_the_app_uses_exists() -> None:
    sources = [WEB_DIR / "js" / name for name in ("app.js", "editor.js", "api.js")]
    text = "\n".join(path.read_text(encoding="utf-8") for path in sources)
    used = set(re.findall(r'\bt\("(\w+)"', text)) | set(re.findall(r'"(err[A-Z]\w+)"', text))
    used |= {f"kvkk{n}" for n in range(1, 8)} if "kvkk${n}" in text else set()
    script = "import {TEXTS} from './js/i18n.js';console.log(JSON.stringify(Object.keys(TEXTS.en)))"
    done = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=WEB_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    defined = set(json.loads(done.stdout))
    assert sorted(key for key in used if key not in defined and key != "raw") == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_scripts_are_valid_javascript() -> None:
    for script in JS_FILES:
        done = subprocess.run(
            ["node", "--check", str(script)], capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, f"{script.name}: {done.stderr}"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_logic_of_the_interface() -> None:
    done = subprocess.run(
        [
            "node",
            "--test",
            *(str(path) for path in sorted((WEB_DIR / "tests").glob("*.test.mjs"))),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]


def test_the_web_app_can_be_switched_off(settings: Settings) -> None:
    off = TestClient(create_app(settings.model_copy(update={"web_enabled": False})))
    assert off.get("/panel/").status_code == 404
    assert off.get("/health").status_code == 200


def test_a_missing_folder_serves_nothing(tmp_path: Path, app) -> None:  # type: ignore[no-untyped-def]
    assert mount_web(app, tmp_path) is False


PAGES = ("hakkimizda", "ne-yapiyoruz", "misyon-ve-vizyon", "ekibimiz", "iletisim")


def test_the_promotional_site_is_at_the_root(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200 and "Doğru kapıya doğru anahtarla" in page.text
    assert page.headers["cache-control"] == "no-cache"
    for name in PAGES:
        assert client.get(f"/{name}/").status_code == 200
        moved = client.get(f"/{name}", follow_redirects=False)
        assert moved.status_code in (301, 307) and moved.headers["location"] == f"/{name}/"
    assert "javascript" in client.get("/three.js").headers["content-type"]
    assert client.get("/assets/mark.svg").status_code == 200
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/docs").status_code == 200
    assert client.get("/design-dna.json").status_code == 404  # only pages, scripts and styles


def test_old_addresses_still_lead_somewhere(client: TestClient) -> None:
    for old, new in (
        ("/panel", "/panel/"),
        ("/tanitim", "/"),
        ("/tanitim/iletisim/", "/iletisim/"),
        ("/?reset=abc", "/panel/?reset=abc"),
        ("/tanitim//evil.example", "/evil.example"),
    ):
        answer = client.get(old, follow_redirects=False)
        assert answer.status_code in (301, 307), old
        assert answer.headers["location"] == new
        assert answer.headers["cache-control"] == "no-store"


def test_the_extension_package_is_offered_only_when_it_was_built(
    tmp_path: Path,
) -> None:
    (tmp_path / "index.html").write_text("x", encoding="utf-8")
    bare = FastAPI()
    assert mount_web(bare, tmp_path) is True
    url = "/panel/downloads/hirelign-eklenti.zip"
    client = TestClient(bare)
    assert client.head(url).status_code == client.get(url).status_code == 404
    (tmp_path / "downloads").mkdir()
    (tmp_path / "downloads" / "hirelign-eklenti.zip").write_bytes(b"PK")
    assert client.head(url).status_code == 200
    answer = client.get(url)
    assert answer.content == b"PK" and answer.headers["content-type"] == "application/zip"


def test_the_site_links_stay_inside_the_site() -> None:
    pages = [SITE_DIR / "index.html", *SITE_DIR.glob("*/index.html")]
    assert len(pages) == 6
    for page in pages:
        html = page.read_text(encoding="utf-8")
        assert ("<base " in html) == (page.parent != SITE_DIR)  # links start at the root
        for link in re.findall(r'(?:href|src)="([^"#]+)', html):
            if link in ("/panel/", "../", "./") or link.startswith("index.html"):
                continue
            assert "//" not in link and not link.startswith("/"), f"{page.parent.name}: {link}"
            target = SITE_DIR / link
            assert target.is_file() or (target / "index.html").is_file(), link


def test_the_site_signs_in_and_writes_to_this_server_only() -> None:
    script = (SITE_DIR / "interface.js").read_text("utf-8")
    known = create_app().openapi()["paths"]
    for path in re.findall(r"'(/api/v1/[^']+)'", script):
        assert path in known, path
    assert "sessionStorage.setItem(tokenKey" in script and "localStorage" not in script
    texts = [script, (SITE_DIR / "pages.js").read_text("utf-8")]
    for page in [SITE_DIR / "index.html", *SITE_DIR.glob("*/index.html")]:
        html = page.read_text("utf-8")
        texts.append(html)
        assert 'data-version="2026-12-22.2"' in html and 'minlength="12"' in html
        assert "register-name" not in html and "seçmedikçe saklanmaz" not in html
    for text in texts:
        assert "/api/v1/contact" not in text and "ADRES" not in text and "8020" not in text
    contact = (SITE_DIR / "iletisim" / "index.html").read_text("utf-8")
    assert 'action="/api/v1/site/contact"' in contact
    assert re.search(r'<input type="checkbox" name="allow">', contact)  # optional, starts empty


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_doors_of_the_site_open_at_every_width() -> None:
    root = SITE_DIR.parent
    script = root / "tests" / "site" / "navigation-test.cjs"
    done = subprocess.run(
        ["node", str(script)], cwd=root, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.count("passed") == 6


def test_a_missing_site_folder_serves_nothing(tmp_path: Path, app) -> None:  # type: ignore[no-untyped-def]
    assert mount_site(app, tmp_path) is False


def test_job_listings_open_in_a_new_tab_without_leaking_the_page() -> None:
    for script in (WEB_DIR / "js").glob("*.js"):
        source = script.read_text("utf-8")
        opened = re.findall(r'target: "_blank", rel: "([^"]*)"', source)
        assert len(opened) == source.count('target: "_blank"'), script.name
        assert all({"noopener", "noreferrer"} <= set(rel.split()) for rel in opened), script.name
    assert 'target: "_blank"' in (WEB_DIR / "js" / "panel.js").read_text("utf-8")


def test_every_consent_statement_text_exists_in_both_languages_and_both_boxes_are_needed() -> None:
    source = (WEB_DIR / "js" / "app.js").read_text("utf-8")
    texts = (WEB_DIR / "js" / "i18n.js").read_text("utf-8")

    assert "!(main.checked && abroad.checked)" in source
    for key in ("consentX1", "consentX4", "consentCheckAbroad", "consentCheckMain"):
        assert texts.count(f"{key}:") == 2


def test_the_about_page_is_in_the_app_after_consent_in_both_languages() -> None:
    source = (WEB_DIR / "js" / "app.js").read_text("utf-8")
    texts = (WEB_DIR / "js" / "i18n.js").read_text("utf-8")

    view = source[source.index("function pageView()") :]
    assert view.index("if (!state.accepted)") < view.index("aboutView()")
    for key in ("aboutLead", "aboutP5", "aboutTeam"):
        assert texts.count(f"{key}:") == 2
