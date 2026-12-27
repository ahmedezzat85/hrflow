"""The built Contracts and Support Desk pages (support/fe), served by the API's own process so pages and API share
one hostname and always come from the same image.

- /contracts/... and /desk/... return that app's page; the app's router shows the right screen.
- /assets/... are the built files. Their names carry a content hash, so browsers keep them for a year.
- The pages themselves are never cached, so a release is picked up on the next load.

Without a build (development, backend tests) the page routes answer 404 and the API works as before.
"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

# Where support/Dockerfile puts the build output.
DEFAULT_PAGES_DIR = Path(__file__).resolve().parent.parent / "pages"

ENTRIES = {"contracts": "contracts.html", "desk": "desk.html"}

# Pages load only their own scripts, styles and API; nothing else may frame or run in them.
PAGE_HEADERS = {
    "Cache-Control": "no-cache",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
}
ASSET_CACHE = "public, max-age=31536000, immutable"


class _Assets(StaticFiles):
    async def get_response(self, path: str, scope: Scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = ASSET_CACHE
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response


def add_pages(app: FastAPI, pages_dir: Path | None = None) -> None:
    root = Path(pages_dir) if pages_dir is not None else DEFAULT_PAGES_DIR
    built = {name: root / file for name, file in ENTRIES.items() if (root / file).is_file()}

    def page(name: str) -> FileResponse:
        file = built.get(name)
        if file is None:
            raise HTTPException(status_code=404)
        return FileResponse(file, media_type="text/html; charset=utf-8", headers=PAGE_HEADERS)

    def entry(name: str):
        # The entry is fixed when the route is made; the request's path and query never choose it.
        def show() -> FileResponse:
            return page(name)

        return show

    for name in ENTRIES:
        show = entry(name)
        app.add_api_route(f"/{name}", show, methods=["GET"], include_in_schema=False)
        app.add_api_route(f"/{name}/{{path:path}}", show, methods=["GET"], include_in_schema=False)

    if (root / "assets").is_dir():
        app.mount("/assets", _Assets(directory=root / "assets"), name="assets")
