"""Screenshots of the kitchen-sink pages for VisualCI.

Serves the built docs (docs/_build/html), then takes a full-page screenshot of
each kitchen-sink page in light and dark mode, and one of the search dialog,
into $VISUALCI_OUT. Requests to other hosts are blocked, and external images
get a plain placeholder, so every run sees the same page.
"""

import functools
import http.server
import os
import pathlib
import struct
import threading
import zlib

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
SITE = ROOT / "docs" / "_build" / "html"
OUT = pathlib.Path(os.environ.get("VISUALCI_OUT", ROOT / "visualci-out"))

PAGES = [
    "index",
    "admonitions",
    "api",
    "blocks",
    "generic",
    "images",
    "lists",
    "structure",
    "tables",
    "typography",
]


def placeholder_png(size=200):
    """A plain grey PNG, served in place of external images."""
    row = b"\x00" + b"\x9a\xa5\xb1" * size
    data = zlib.compress(row * size)

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", data) + chunk(b"IEND", b"")


def settle(page):
    page.evaluate(
        """async () => {
            for (const img of document.images) img.loading = "eager";
            await Promise.all([...document.images].map((img) => img.decode().catch(() => {})));
            await document.fonts.ready;
        }"""
    )
    page.wait_for_timeout(300)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/examples/kitchen-sink/"
    local = base.split("/examples/")[0] + "/"
    image = placeholder_png()

    def route(route):
        if route.request.url.startswith(local):
            route.continue_()
        elif route.request.resource_type == "image":
            route.fulfill(body=image, content_type="image/png")
        else:
            route.abort()

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for scheme in ("light", "dark"):
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                color_scheme=scheme,
                reduced_motion="reduce",
            )
            context.route("**/*", route)
            page = context.new_page()
            for name in PAGES:
                page.goto(f"{base}{name}.html", wait_until="networkidle")
                settle(page)
                page.screenshot(path=OUT / f"kitchen-sink_{name}-{scheme}.png", full_page=True, animations="disabled")

            # The search dialog (Ctrl+K), over the kitchen-sink index.
            page.goto(f"{base}index.html", wait_until="networkidle")
            settle(page)
            page.keyboard.press("Control+k")
            page.locator("#pst-search-dialog").wait_for(state="visible")
            page.wait_for_timeout(300)
            page.screenshot(path=OUT / f"search-dialog-{scheme}.png", animations="disabled")
            context.close()
        browser.close()
    server.shutdown()


if __name__ == "__main__":
    main()
