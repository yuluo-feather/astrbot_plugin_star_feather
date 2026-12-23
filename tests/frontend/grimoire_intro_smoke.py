"""本地 smoke：秘典序幕的模态可访问性、跳过策略与焦点交接。

运行：python tests/frontend/grimoire_intro_smoke.py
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
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:{}".format(port)
    failures = []

    def check(name, condition, detail=""):
        if not condition:
            failures.append("{}: {}".format(name, detail))

    try:
        with sync_playwright() as p:
            browser = launch(p)
            page = browser.new_page(viewport={"width": 1180, "height": 900})
            page.add_init_script(FAKE_BRIDGE)
            page.goto(base + "/", wait_until="load")
            intro = page.locator("#grimoire-intro")
            check("intro.native_dialog", intro.evaluate("el => el.tagName === 'DIALOG'"))
            check("intro.open_modal", intro.evaluate("el => el.open && el.getAttribute('aria-modal') === 'true'"))
            check("intro.initial_focus", page.evaluate("document.activeElement.id") == "intro-open")
            book_geometry = page.evaluate("""() => {
              const book = document.querySelector('.intro-book');
              const pages = book.querySelector('.book-pages');
              const cover = book.querySelector('.book-cover');
              const leaf = book.querySelector('.book-leaf');
              const rect = (node) => node.getBoundingClientRect();
              const b = rect(book), p = rect(pages), c = rect(cover), l = rect(leaf);
              return {
                coverSpineOffset: Math.abs(c.left - (b.left + b.width / 2)),
                coverPageWidthDelta: Math.abs(c.width - p.width / 2),
                leafStartsAtSpine: Math.abs(l.left - (p.left + p.width / 2)),
                leafPageWidthDelta: Math.abs(l.width - p.width / 2),
                leftPageHiddenBeforeOpen: getComputedStyle(pages.querySelector('.spread-page-left')).opacity === '0',
                leaves: book.querySelectorAll('.book-leaf').length,
                hasInnerCover: Boolean(cover.querySelector('.book-cover-inner')),
                hasOpenSpread: Boolean(pages.querySelector('.book-spread .spread-page')),
                spreadPages: pages.querySelectorAll('.book-spread .spread-page').length,
                spreadBackground: getComputedStyle(pages.querySelector('.book-spread')).backgroundColor,
                stageWidth: document.querySelector('.intro-stage').getBoundingClientRect().width,
                leftCardPosition: parseFloat(getComputedStyle(document.querySelector('.intro-card-left')).left),
                rightCardPosition: parseFloat(getComputedStyle(document.querySelector('.intro-card-right')).right),
                crystalPosition: parseFloat(getComputedStyle(document.querySelector('.intro-crystal')).right),
              };
            }""")
            check("intro.cover_hinges_at_spine", book_geometry["coverSpineOffset"] <= 8, str(book_geometry))
            check("intro.cover_matches_right_page", book_geometry["coverPageWidthDelta"] <= 12, str(book_geometry))
            check("intro.leaves_share_spine", book_geometry["leafStartsAtSpine"] <= 2, str(book_geometry))
            check("intro.leaves_match_page_width", book_geometry["leafPageWidthDelta"] <= 2, str(book_geometry))
            check("intro.inner_cover_and_spread_exist", book_geometry["hasInnerCover"] and book_geometry["hasOpenSpread"], str(book_geometry))
            check("intro.two_page_spread", book_geometry["spreadPages"] == 2, str(book_geometry))
            check("intro.left_page_hidden_until_open", book_geometry["leftPageHiddenBeforeOpen"] and book_geometry["spreadBackground"] in ("rgba(0, 0, 0, 0)", "transparent"), str(book_geometry))
            check("intro.cards_restored_to_original_positions", abs(book_geometry["leftCardPosition"] / book_geometry["stageWidth"] - .09) < .02 and abs(book_geometry["rightCardPosition"] / book_geometry["stageWidth"] - .08) < .02 and abs(book_geometry["crystalPosition"] / book_geometry["stageWidth"] - .17) < .02, str(book_geometry))
            check("intro.three_real_leaves", book_geometry["leaves"] == 3, str(book_geometry))
            page.keyboard.press("Tab")
            check("intro.tab_order", page.evaluate("document.activeElement.id") == "intro-skip")
            page.keyboard.press("Tab")
            check("intro.tab_wrap", page.evaluate("document.activeElement.id") == "intro-open")
            page.keyboard.press("Escape")
            page.wait_for_function("!document.querySelector('#grimoire-intro').open", timeout=2500)
            check("intro.escape_focus_return", page.evaluate("document.activeElement.id") == "tab-daily")
            check("intro.session_seen", page.evaluate("sessionStorage.getItem('star-feather:grimoire-intro-seen') === '1'"))
            page.reload(wait_until="load")
            check("intro.session_skip", page.evaluate("!document.querySelector('#grimoire-intro').open"))
            page.close()

            animation = browser.new_page(viewport={"width": 1180, "height": 900})
            animation.add_init_script(FAKE_BRIDGE)
            animation.goto(base + "/", wait_until="load")
            animation.click("#intro-open")
            animation.wait_for_function(
                "document.querySelector('#grimoire-intro').dataset.opened === 'true'",
                timeout=6500,
            )
            motion_state = animation.evaluate("""() => ({
              book: getComputedStyle(document.querySelector('.intro-book')).transform,
              cover: getComputedStyle(document.querySelector('.book-cover')).transform,
              leaves: [...document.querySelectorAll('.book-leaf')].map(el => getComputedStyle(el).transform),
              innerCoverOpacity: getComputedStyle(document.querySelector('.book-cover-inner')).opacity,
              spreadTransform: getComputedStyle(document.querySelector('.book-spread')).transform,
              leftPageOpacity: getComputedStyle(document.querySelector('.spread-page-left')).opacity,
              introStillOpen: document.querySelector('#grimoire-intro').open,
            })""")
            check("intro.opening_centers_two_page_spread", motion_state["book"] != "none", str(motion_state))
            check("intro.cover_opens_on_hinge", motion_state["cover"] != "none", str(motion_state))
            check("intro.pages_turn_in_sequence", len(motion_state["leaves"]) == 3 and all(value != "none" for value in motion_state["leaves"]), str(motion_state))
            check("intro.inner_spread_revealed", float(motion_state["innerCoverOpacity"]) > 0.9 and motion_state["spreadTransform"] != "none" and float(motion_state["leftPageOpacity"]) > 0.9, str(motion_state))
            animation.close()

            deep = browser.new_page(viewport={"width": 1180, "height": 900})
            deep.add_init_script(FAKE_BRIDGE)
            deep.goto(base + "/?tab=cards", wait_until="load")
            check("intro.deep_link_skip", deep.evaluate("!document.querySelector('#grimoire-intro').open"))
            deep.close()

            page = browser.new_page(viewport={"width": 1180, "height": 900})
            page.add_init_script(FAKE_BRIDGE)
            page.goto(with_intro_skipped(base + "/"), wait_until="load")
            page.wait_for_selector(".user", timeout=5000)
            page.click("#hero-start")
            check("hero.focus_moves_before_hide", page.evaluate(
                "() => document.activeElement.id === 'tab-preview' "
                "&& document.querySelector('#panel-daily').getAttribute('aria-hidden') === 'true' "
                "&& document.querySelector('#panel-daily').inert "
                "&& !document.querySelector('#panel-daily').contains(document.activeElement)"
            ))
            page.close()
            browser.close()
    finally:
        server.shutdown()

    if failures:
        for failure in failures:
            print("FAIL: " + failure)
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
