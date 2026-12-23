"""本地 smoke：牌典知识层接入、检索筛选与正逆位阅读切换。

运行：python tests/frontend/tarot_library_smoke.py [views/star-feather]
需要 Playwright 与可用的本地 Chromium / Edge。
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

DEFAULT_VIEW_DIR = Path(__file__).resolve().parents[2] / "views" / "star-feather"


def main():
    view_dir = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_VIEW_DIR
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP: playwright not installed")
        return 2
    from _browser import launch, with_intro_skipped
    from host_contract_smoke import FAKE_BRIDGE
    if not view_dir.is_dir():
        print("SKIP: view dir not found: " + str(view_dir))
        return 2

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(view_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = with_intro_skipped(f"http://127.0.0.1:{server.server_port}/?tab=cards")
    failures = []

    def check(name, condition, detail=""):
        if not condition:
            failures.append(f"{name}: {detail}")

    try:
        with sync_playwright() as playwright:
            browser = launch(playwright)
            page = browser.new_page(viewport={"width": 1280, "height": 1000})
            page.add_init_script(FAKE_BRIDGE)
            page.goto(url, wait_until="load")
            page.wait_for_selector(".card-cell", timeout=6000)
            check("index.theme", "未知、启程与信任" in page.locator(".card-theme").first.inner_text())
            check("index.core", "带着赤子之心" in page.locator(".card-core-preview").first.inner_text())
            page.locator("#card-search").fill("信任直觉")
            check("search.keywords", page.locator(".card-cell").count() == 1)
            page.locator("#card-search").fill("不存在的牌")
            check("search.empty", page.locator(".cards-empty").count() == 1)
            page.locator("#card-search").fill("")
            page.locator(".card-cell").first.click()
            page.wait_for_selector("#card-modal:not(.hidden) .knowledge-core-text", timeout=5000)
            check("detail.knowledge", "带着赤子之心" in page.locator(".knowledge-core-text").inner_text())
            check("detail.facets", page.locator(".facet-card").count() == 3)
            check("detail.imagery", page.locator(".imagery-tag").count() == 4)
            page.locator('#card-orient button[data-upright="0"]').click()
            check("detail.reversed", "准备不足" in page.locator(".knowledge-core-text").inner_text())
            check("detail.energy", "过度能量" in page.locator(".energy-mark").inner_text())
            browser.close()
    except Exception as error:
        failures.append(f"browser: {type(error).__name__}: {error}")
    finally:
        server.shutdown()
        server.server_close()

    if failures:
        print("FAIL")
        for failure in failures:
            print("- " + failure)
        return 1
    print("PASS: knowledge-first index, search, facets, imagery and orientation switch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
