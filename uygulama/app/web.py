"""Serve the promotional site (``site/``) at ``/`` and the app (``web/``) under ``/panel/``.

Same origin means neither needs CORS or an address to configure. The app is a PWA: a browser can
install it (desktop and phone). Nothing here reads a CV: the files are static.

There is no catch-all mount at ``/``: every page and file of the site is a route of its own, made
from what is in the folder at startup, and only the asset folders are mounted. Any other path is
the API's (or a 404 with the API's own error body); the names in ``RESERVED`` are never the site's.
"""

from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
SITE_DIR = Path(__file__).resolve().parent.parent / "site"
PANEL_URL = "/panel"
OLD_SITE_URL = "/tanitim"
EXTENSION_ZIP = "downloads/hirelign-eklenti.zip"

# Every file is checked again on each visit (a conditional request: an unchanged file costs a 304),
# so an update of the app lands at once instead of after the browser's cache runs out.
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
_ENTRY_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/sw.js": "sw.js",
    "/manifest.webmanifest": "manifest.webmanifest",
}
_OLD_WORKER = "sw-old.js"  # what ``/sw.js`` answers: the worker of the time the app was at ``/``
_MEDIA_TYPES = {
    "sw.js": "text/javascript",
    _OLD_WORKER: "text/javascript",
    "manifest.webmanifest": "application/manifest+json",
}
_FOLDERS = ("css", "js", "icons")

# The site: the kinds of file served from its root, the folders mounted, the names it cannot take.
_SITE_FILES = {".html", ".js", ".css"}
_SITE_FOLDERS = ("css", "js", "assets")
RESERVED = frozenset(
    {"api", "health", "docs", "redoc", "openapi.json", "panel", "tanitim", "sw.js"}
)


def _protect(response: Response, *, revalidate: bool) -> Response:
    response.headers["Cache-Control"] = "no-cache" if revalidate else "public, max-age=3600"
    for key, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    return response


class WebFiles(StaticFiles):
    """Static files with the headers a PWA needs."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        return _protect(await super().get_response(path, scope), revalidate=True)


def _file(path: Path) -> Callable[[], Awaitable[Response]]:
    async def serve() -> Response:
        response = FileResponse(path, media_type=_MEDIA_TYPES.get(path.name))
        return _protect(response, revalidate=True)

    return serve


def _redirect(target: str, request: Request) -> RedirectResponse:
    """To ``target`` on this server, with the query of the request."""
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"{target}{query}", headers={"Cache-Control": "no-store"})


def _redirect_to(target: str) -> Callable[[Request], Awaitable[Response]]:
    async def move(request: Request) -> Response:
        return _redirect(target, request)

    return move


def mount_web(application: FastAPI, directory: Path = WEB_DIR) -> bool:
    """Serve the app under ``/panel/``; False, serving nothing, if ``directory`` has no page."""
    if not (directory / "index.html").is_file():
        return False
    router = APIRouter(include_in_schema=False)  # the app is not part of the API's documentation

    async def extension() -> Response:
        package = directory / EXTENSION_ZIP  # looked for on every request: it is built apart
        if not package.is_file():
            raise HTTPException(status_code=404)
        name = package.name
        return _protect(
            FileResponse(package, media_type="application/zip", filename=name), revalidate=True
        )

    for url, name in _ENTRY_FILES.items():
        router.add_api_route(f"{PANEL_URL}{url}", _file(directory / name), methods=["GET"])
    router.add_api_route(PANEL_URL, _redirect_to(f"{PANEL_URL}/"), methods=["GET"])
    router.add_api_route(f"{PANEL_URL}/{EXTENSION_ZIP}", extension, methods=["GET", "HEAD"])
    if (directory / _OLD_WORKER).is_file():
        router.add_api_route("/sw.js", _file(directory / _OLD_WORKER), methods=["GET"])
    application.include_router(router)
    for folder in _FOLDERS:
        if (directory / folder).is_dir():
            application.mount(
                f"{PANEL_URL}/{folder}",
                WebFiles(directory=directory / folder),
                name=f"web-{folder}",
            )
    return True


def mount_site(application: FastAPI, directory: Path = SITE_DIR) -> bool:
    """Serve the promotional site at ``/``; False if it is missing (``/`` then opens the app).

    Its root files, ``<page>/`` for each folder with an ``index.html``, and its asset folders.
    """
    router = APIRouter(include_in_schema=False)
    found = (directory / "index.html").is_file()

    async def home(request: Request) -> Response:
        # A reset link mailed when the app was at "/" (and a server without a site) go to the app.
        if "reset" in request.query_params or not found:
            return _redirect(f"{PANEL_URL}/", request)
        return _protect(FileResponse(directory / "index.html"), revalidate=True)

    router.add_api_route("/", home, methods=["GET"])

    if found:
        for item in sorted(directory.iterdir()):
            if item.name in RESERVED or item.name.startswith("."):
                continue
            if item.is_file() and item.suffix in _SITE_FILES:
                router.add_api_route(f"/{item.name}", _file(item), methods=["GET"])
            elif (
                item.is_dir() and item.name not in _SITE_FOLDERS and (item / "index.html").is_file()
            ):
                page = _file(item / "index.html")
                router.add_api_route(f"/{item.name}/", page, methods=["GET"])
                router.add_api_route(f"/{item.name}/index.html", page, methods=["GET"])
                router.add_api_route(
                    f"/{item.name}", _redirect_to(f"/{item.name}/"), methods=["GET"]
                )

        async def old_address(request: Request, path: str = "") -> Response:
            # One leading slash: "//name" would be the address of another server.
            return _redirect("/" + path.lstrip("/\\"), request)

        router.add_api_route(OLD_SITE_URL, old_address, methods=["GET"])
        router.add_api_route(OLD_SITE_URL + "/{path:path}", old_address, methods=["GET"])
    application.include_router(router)
    if found:
        for folder in _SITE_FOLDERS:
            if (directory / folder).is_dir():
                application.mount(
                    f"/{folder}", WebFiles(directory=directory / folder), name=f"site-{folder}"
                )
    return found
