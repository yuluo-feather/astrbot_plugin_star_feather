"""本地 smoke：秘典序幕的模态可访问性、跳过策略与焦点交接。

运行：python tests/frontend/grimoire_intro_smoke.py
"""
import functools
import http.server
import re
import sys
import threading
from pathlib import Path

DEFAULT_VIEW_DIR = Path(__file__).resolve().parents[2] / "views" / "star-feather"

INTRO_RECORDER = r"""
(() => {
  window.__introAnims = [];
  const original = Element.prototype.animate;
  Element.prototype.animate = function (frames, options) {
    const classList = this.classList;
    const isCover = classList && classList.contains("book-cover");
    const isLeaf = classList && classList.contains("book-leaf");
    if (!isCover && !isLeaf) return original.apply(this, arguments);
    const list = Array.isArray(frames) ? frames : [frames];
    const record = {
      kind: isCover ? "cover" : "leaf",
      index: isLeaf ? [...document.querySelectorAll(".book-leaf")].indexOf(this) : -1,
      start: performance.now(),
      transforms: list.map((frame) => (frame && frame.transform) || ""),
      duration: options && options.duration,
      delay: (options && options.delay) || 0,
    };
    window.__introAnims.push(record);
    const animation = original.apply(this, arguments);
    animation.finished.then(() => { record.end = performance.now(); }, () => {});
    return animation;
  };
})();
"""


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
              const wrap = book.closest('.intro-book-wrap');
              const page = pages.querySelector('.spread-page');
              const spine = book.querySelector('.book-spine');
              const leaves = [...book.querySelectorAll('.book-leaf')];
              const faces = [...book.querySelectorAll('.leaf-front, .leaf-back')];
              const faceZ = (node) => Math.round(new DOMMatrixReadOnly(getComputedStyle(node).transform).m43 * 100) / 100;
              const leafSideBefore = leaf.dataset.side;
              leaf.dataset.side = 'left';
              const leftSideLeafOrigin = getComputedStyle(leaf).transformOrigin;
              leaf.dataset.side = leafSideBefore;
              return {
                leafOrigin: getComputedStyle(leaf).transformOrigin,
                leftSideLeafOrigin,
                coverOrigin: getComputedStyle(cover).transformOrigin,
                leafSides: [...book.querySelectorAll('.book-leaf')].map(n => n.dataset.side),
                gutterPresent: Boolean(pages.querySelector('.book-gutter')),
                spineOpacity: getComputedStyle(spine).opacity,
                spineZIndex: Number(getComputedStyle(spine).zIndex),
                spineZ: faceZ(spine),
                pagesZIndex: Number(getComputedStyle(pages).zIndex),
                coverRestZ: faceZ(cover),
                coverFrontZ: faceZ(cover.querySelector('.book-cover-front')),
                coverInnerZ: faceZ(cover.querySelector('.book-cover-inner')),
                leafFrontZ: faceZ(faces[0]),
                leafBackZ: faceZ(faces[1]),
                leafRestZ: leaves.map(faceZ),
                leafRestZIndex: leaves.map(el => Number(getComputedStyle(el).zIndex)),
                leafCountVar: getComputedStyle(book).getPropertyValue('--leaf-count').trim(),
                closedLeftStackOpacity: getComputedStyle(pages, '::after').opacity,
                closedRightStackOpacity: getComputedStyle(pages, '::before').opacity,
                bookWrapRatio: wrap.offsetWidth / wrap.offsetHeight,
                spreadPageRatio: page.offsetWidth / page.offsetHeight,
                coverSpineOffset: Math.abs(c.left - (b.left + b.width / 2)),
                coverPageWidthDelta: Math.abs(c.width - p.width / 2),
                leafStartsAtSpine: Math.abs(l.left - (p.left + p.width / 2)),
                leafPageWidthDelta: Math.abs(l.width - p.width / 2),
                hasBaseRightPage: Boolean(pages.querySelector('.spread-page-right')),
                leaves: book.querySelectorAll('.book-leaf').length,
                leafPageTexts: [...book.querySelectorAll('.book-leaf .leaf-front, .book-leaf .leaf-back')]
                  .map(el => el.textContent.replace(/\s+/g, ' ').trim()),
                hasInnerCover: Boolean(cover.querySelector('.book-cover-inner')),
                hasOpenSpread: Boolean(pages.querySelector('.book-spread .spread-page')),
                spreadPages: pages.querySelectorAll('.book-spread .spread-page').length,
                spreadBackground: getComputedStyle(pages.querySelector('.book-spread')).backgroundColor,
                stageWidth: document.querySelector('.intro-stage').getBoundingClientRect().width,
                leftCardPosition: parseFloat(getComputedStyle(document.querySelector('.intro-card-left')).left),
                rightCardPosition: parseFloat(getComputedStyle(document.querySelector('.intro-card-right')).right),
                crystalPosition: parseFloat(getComputedStyle(document.querySelector('.intro-crystal')).right),
                leafBackface: getComputedStyle(leaf).backfaceVisibility,
                coverBackface: getComputedStyle(cover).backfaceVisibility,
              };
            }""")
            check("intro.cover_hinges_at_spine", book_geometry["coverSpineOffset"] <= 8, str(book_geometry))
            check("intro.cover_matches_right_page", book_geometry["coverPageWidthDelta"] <= 12, str(book_geometry))
            check("intro.golden_ratio_geometry",
                  abs(book_geometry["bookWrapRatio"] - 1.2360679775) < 0.02
                  and abs(book_geometry["spreadPageRatio"] - 0.61803398875) < 0.02,
                  str(book_geometry))
            check("intro.gutter_and_closed_spine",
                  book_geometry["gutterPresent"]
                  and abs(float(book_geometry["spineOpacity"]) - 1) < 0.05
                  and book_geometry["spineZ"] < 0
                  and book_geometry["spineZIndex"] < book_geometry["pagesZIndex"]
                  and float(book_geometry["closedLeftStackOpacity"]) < 0.05
                  and float(book_geometry["closedRightStackOpacity"]) > 0.95,
                  str(book_geometry))
            check("intro.leaf_stack_top_is_first_page",
                  book_geometry["leafRestZ"] == [15.3, 13.7, 12.1, 10.5, 8.9, 7.3, 5.7, 4.1, 2.5]
                  and book_geometry["leafRestZIndex"] == list(range(9, 0, -1))
                  and book_geometry["leafRestZ"][0] < book_geometry["coverRestZ"],
                  str(book_geometry))
            check("intro.face_z_separation",
                  abs(book_geometry["coverFrontZ"] - book_geometry["coverInnerZ"]) >= 2.5
                  and abs(book_geometry["leafFrontZ"] - book_geometry["leafBackZ"]) >= 0.5,
                  str(book_geometry))
            check("intro.leaf_count_var_matches",
                  book_geometry["leafCountVar"] == "9", str(book_geometry))
            check("intro.flip_axis_at_inner_edge",
                  book_geometry["leafOrigin"].startswith("0px")
                  and book_geometry["coverOrigin"].startswith("0px")
                  and book_geometry["leftSideLeafOrigin"].split(" ")[0] not in ("0px", "0%")
                  and book_geometry["leafSides"] == ["right"] * 9,
                  str(book_geometry))
            check("intro.leaves_share_spine", book_geometry["leafStartsAtSpine"] <= 2, str(book_geometry))
            check("intro.leaves_match_page_width", book_geometry["leafPageWidthDelta"] <= 2, str(book_geometry))
            check("intro.inner_cover_and_spread_exist", book_geometry["hasInnerCover"] and book_geometry["hasOpenSpread"], str(book_geometry))
            check("intro.base_right_page", book_geometry["spreadPages"] == 1, str(book_geometry))
            check("intro.base_right_page_below_leaves", book_geometry["hasBaseRightPage"] and book_geometry["spreadBackground"] in ("rgba(0, 0, 0, 0)", "transparent"), str(book_geometry))
            check("intro.cards_restored_to_original_positions", abs(book_geometry["leftCardPosition"] / book_geometry["stageWidth"] - .09) < .02 and abs(book_geometry["rightCardPosition"] / book_geometry["stageWidth"] - .08) < .02 and abs(book_geometry["crystalPosition"] / book_geometry["stageWidth"] - .17) < .02, str(book_geometry))
            check("intro.nine_real_leaves", book_geometry["leaves"] == 9, str(book_geometry))
            check("intro.every_leaf_face_has_unique_text",
                  len(book_geometry["leafPageTexts"]) == 18
                  and len(set(book_geometry["leafPageTexts"])) == 18
                  and all(book_geometry["leafPageTexts"]),
                  str(book_geometry["leafPageTexts"]))
            check("intro.backfaces_visible", book_geometry["leafBackface"] == "visible"
                  and book_geometry["coverBackface"] == "visible", str(book_geometry))
            page.keyboard.press("Tab")
            check("intro.tab_order", page.evaluate("document.activeElement.id") == "intro-skip")
            page.keyboard.press("Tab")
            check("intro.tab_order_remember", page.evaluate("document.activeElement.id") == "intro-remember")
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
            animation.add_init_script(INTRO_RECORDER)
            animation.goto(base + "/", wait_until="load")
            animation.click("#intro-open")
            animation.wait_for_timeout(500)
            check("intro.base_right_page_always_visible", animation.evaluate("""() => {
              return !document.querySelector('.spread-page-left')
                && parseFloat(getComputedStyle(document.querySelector('.spread-page-right')).opacity) > 0.9;
            }"""))
            check("intro.actions_recede_on_open", animation.evaluate("""() => {
              return parseFloat(getComputedStyle(document.querySelector('.intro-actions')).opacity) < 0.95;
            }"""))
            animation.wait_for_function(
                "document.querySelector('#grimoire-intro').dataset.opened === 'true'",
                timeout=6500,
            )
            motion_state = animation.evaluate("""() => ({
              book: getComputedStyle(document.querySelector('.intro-book')).transform,
              cover: getComputedStyle(document.querySelector('.book-cover')).transform,
              leaves: [...document.querySelectorAll('.book-leaf')].map(el => getComputedStyle(el).transform),
              leafLandedZ: [...document.querySelectorAll('.book-leaf')].map(
                el => Math.round(new DOMMatrixReadOnly(getComputedStyle(el).transform).m43 * 100) / 100),
              innerCoverOpacity: getComputedStyle(document.querySelector('.book-cover-inner')).opacity,
              spreadTransform: getComputedStyle(document.querySelector('.book-spread')).transform,
              rightPageOpacity: getComputedStyle(document.querySelector('.spread-page-right')).opacity,
              introStillOpen: document.querySelector('#grimoire-intro').open,
              coverZIndex: getComputedStyle(document.querySelector('.book-cover')).zIndex,
              leafGlazes: document.querySelectorAll('.book-leaf .leaf-glaze').length,
              leafZIndexes: [...document.querySelectorAll('.book-leaf')].map(
                el => Number(getComputedStyle(el).zIndex)),
              spineOpacity: getComputedStyle(document.querySelector('.book-spine')).opacity,
              spineZIndex: Number(getComputedStyle(document.querySelector('.book-spine')).zIndex),
              pagesZIndex: Number(getComputedStyle(document.querySelector('.book-pages')).zIndex),
              turned: parseFloat(getComputedStyle(document.querySelector('.intro-book')).getPropertyValue('--turned')) || 0,
              leftStackOpacity: parseFloat(getComputedStyle(document.querySelector('.book-pages'), '::after').opacity),
              rightStackOpacity: parseFloat(getComputedStyle(document.querySelector('.book-pages'), '::before').opacity),
            })""")
            intro_anims = animation.evaluate("window.__introAnims || []")
            cover_anim = next((item for item in intro_anims if item["kind"] == "cover"), None)
            cover_rotations = [float(value) for value in re.findall(
                r"rotateY\((-?[\d.]+)deg\)", " ".join(cover_anim["transforms"]) if cover_anim else "")]
            leaf_anims = sorted(
                [item for item in intro_anims if item["kind"] == "leaf"],
                key=lambda item: item["index"])
            leaf_rotations = [
                [float(value) for value in re.findall(
                    r"rotateY\((-?[\d.]+)deg\)", " ".join(item["transforms"]))]
                for item in leaf_anims
            ]
            leaf_delays = [item.get("delay", 0) for item in leaf_anims]
            leaf_duration = leaf_anims[0]["duration"] if leaf_anims else 0
            leaves_ok = (
                len(leaf_anims) == 9
                and [item["index"] for item in leaf_anims] == list(range(9))
                and all(values and min(values) <= -179 for values in leaf_rotations)
                and all(leaf_delays[i] > leaf_delays[i - 1] for i in range(1, len(leaf_delays)))
                and all(leaf_delays[i] < leaf_delays[i - 1] + leaf_duration
                        for i in range(1, len(leaf_delays)))
            )
            check("intro.opening_centers_two_page_spread", motion_state["book"] != "none", str(motion_state))
            check("intro.cover_opens_on_hinge", motion_state["cover"] != "none"
                  and cover_anim is not None
                  and cover_anim["duration"] == 980
                  and bool(cover_rotations) and min(cover_rotations) <= -170,
                  str({"motion": motion_state["cover"], "anim": cover_anim}))
            check("intro.pages_fan_in_overlap", len(motion_state["leaves"]) == 9
                  and all(value != "none" for value in motion_state["leaves"])
                  and leaves_ok, str(leaf_anims))
            check("intro.turned_pages_above_cover",
                  int(motion_state["coverZIndex"]) < int(motion_state["pagesZIndex"])
                  and motion_state["leafGlazes"] == 18, str(motion_state))
            check("intro.spine_stays_behind_pages",
                  abs(float(motion_state["spineOpacity"]) - 1) < 0.05
                  and motion_state["spineZIndex"] < motion_state["pagesZIndex"],
                  str(motion_state))
            check("intro.leaf_z_order_flips_after_midline",
                  motion_state["leafZIndexes"] == list(range(1, 10)), str(motion_state))
            check("intro.dynamic_thickness_follows_pages",
                  abs(motion_state["turned"] - 9) < 0.05
                  and motion_state["leftStackOpacity"] > 0.9
                  and motion_state["rightStackOpacity"] < 0.6,
                  str(motion_state))
            check("intro.inner_spread_revealed", float(motion_state["innerCoverOpacity"]) > 0.9 and motion_state["spreadTransform"] != "none" and float(motion_state["rightPageOpacity"]) > 0.9, str(motion_state))
            landed = motion_state["leafLandedZ"]
            check("intro.landed_pages_stack_in_order",
                  len(landed) == 9 and all(landed[i] > landed[i - 1] for i in range(1, 9)),
                  str(landed))
            animation.close()

            mobile = browser.new_page(viewport={"width": 375, "height": 812})
            mobile.add_init_script(FAKE_BRIDGE)
            mobile.goto(base + "/", wait_until="load")
            mobile_geometry = mobile.evaluate("""() => {
              const wrap = document.querySelector('.intro-book-wrap');
              const page = document.querySelector('.spread-page');
              return { wrapRatio: wrap.offsetWidth / wrap.offsetHeight,
                       pageRatio: page.offsetWidth / page.offsetHeight };
            }""")
            check("intro.golden_ratio_mobile",
                  abs(mobile_geometry["wrapRatio"] - 1.2360679775) < 0.03
                  and abs(mobile_geometry["pageRatio"] - 0.61803398875) < 0.03,
                  str(mobile_geometry))
            mobile.close()

            opening_escape = browser.new_page(viewport={"width": 1180, "height": 900})
            opening_escape.add_init_script(FAKE_BRIDGE)
            opening_escape.goto(base + "/", wait_until="load")
            opening_escape.click("#intro-open")
            opening_escape.wait_for_timeout(120)
            opening_escape.keyboard.press("Escape")
            opening_escape.wait_for_function(
                "!document.querySelector('#grimoire-intro').open", timeout=1000)
            check("intro.escape_during_opening",
                  opening_escape.evaluate("!document.querySelector('#grimoire-intro').open"))
            opening_escape.close()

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
