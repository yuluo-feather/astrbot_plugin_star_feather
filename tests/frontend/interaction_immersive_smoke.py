"""本地 smoke：星尘点击反馈与牌义弹窗「沉浸阅读」。

运行：python tests/frontend/interaction_immersive_smoke.py [view_dir]
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

DEFAULT_VIEW_DIR = Path(__file__).resolve().parents[2] / "views" / "star-feather"

STARDUST_AT = r"""
(([selector, dx, dy]) => {
  const target = document.querySelector(selector);
  if (!target) return null;
  const r = target.getBoundingClientRect();
  const x = r.left + r.width / 2 + dx;
  const y = r.top + r.height / 2 + dy;
  target.dispatchEvent(new PointerEvent("pointerdown", {
    bubbles: true, cancelable: true, button: 0, clientX: x, clientY: y,
  }));
  const bursts = [...document.querySelectorAll(".stardust-burst")];
  const burst = bursts[bursts.length - 1];
  return {
    count: bursts.length,
    motes: burst ? burst.querySelectorAll(".stardust-mote").length : 0,
    ariaHidden: burst ? burst.getAttribute("aria-hidden") : null,
    classes: burst ? burst.className : "",
    bodyCursor: getComputedStyle(document.body).cursor,
  };
})
"""

IMMERSIVE_STATE = r"""() => {
  const modal = document.querySelector('#card-modal');
  const panel = modal.querySelector('.modal-panel');
  const button = document.querySelector('#card-immersive');
  const rect = panel.getBoundingClientRect();
  return {
    open: !modal.classList.contains('hidden'),
    modalImmersive: modal.classList.contains('is-immersive'),
    panelImmersive: panel.classList.contains('is-immersive'),
    pressed: button.getAttribute('aria-pressed'),
    text: button.querySelector('span').textContent,
    title: button.title,
    active: document.activeElement.id,
    panelWidth: Math.round(rect.width),
    panelHeight: Math.round(rect.height),
    viewportWidth: window.innerWidth,
    viewportHeight: window.innerHeight,
    name: document.querySelector('#card-modal-name').textContent,
  };
}"""


def main():
    view_dir = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_VIEW_DIR
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP: playwright not installed")
        return 2
    from _browser import launch, with_intro_skipped
    from modal_focus_smoke import FAKE_BRIDGE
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
            page.goto(with_intro_skipped(base + "/"), wait_until="load")
            page.wait_for_selector(".user", timeout=5000)

            burst = page.evaluate(STARDUST_AT, ["#tab-cards", 0, 0])
            check("stardust.burst_emitted", burst and burst["count"] == 1, str(burst))
            check("stardust.seven_motes",
                  burst and burst["motes"] == 7 and "stardust-soft" in burst["classes"], str(burst))
            check("stardust.aria_hidden", burst and burst["ariaHidden"] == "true", str(burst))
            check("stardust.no_custom_cursor",
                  burst and "url(" not in burst["bodyCursor"], str(burst))
            page.wait_for_timeout(900)
            check("stardust.burst_removed",
                  page.evaluate("document.querySelectorAll('.stardust-burst').length") == 0)

            page.click("#tab-cards")
            page.wait_for_selector(".card-cell", timeout=5000)
            page.click(".card-cell")
            page.wait_for_selector("#card-modal:not(.hidden)", timeout=2000)
            page.wait_for_function(
                "document.querySelector('#card-modal-name').textContent === '愚者'", timeout=3000)

            initial = page.evaluate(IMMERSIVE_STATE)
            check("immersive.starts_off",
                  initial["open"] and not initial["modalImmersive"]
                  and not initial["panelImmersive"]
                  and initial["pressed"] == "false"
                  and initial["text"] == "沉浸阅读", str(initial))

            page.click("#card-immersive")
            active = page.evaluate(IMMERSIVE_STATE)
            check("immersive.toggles_on",
                  active["modalImmersive"] and active["panelImmersive"]
                  and active["pressed"] == "true"
                  and active["text"] == "退出沉浸"
                  and "Esc" in active["title"], str(active))
            check("immersive.fills_viewport",
                  active["panelWidth"] >= active["viewportWidth"] - 24
                  and active["panelHeight"] >= active["viewportHeight"] - 24, str(active))

            page.keyboard.press("Escape")
            after_escape = page.evaluate(IMMERSIVE_STATE)
            check("immersive.escape_exits_immersive_first",
                  after_escape["open"] and not after_escape["panelImmersive"]
                  and after_escape["pressed"] == "false"
                  and after_escape["text"] == "沉浸阅读"
                  and after_escape["active"] == "card-immersive", str(after_escape))

            page.click("#card-immersive")
            page.click("#card-modal-close")
            closed = page.evaluate(IMMERSIVE_STATE)
            check("immersive.close_resets_state",
                  not closed["open"] and not closed["modalImmersive"]
                  and not closed["panelImmersive"]
                  and closed["pressed"] == "false"
                  and closed["text"] == "沉浸阅读", str(closed))
            page.close()

            reduced = browser.new_page(viewport={"width": 1180, "height": 900})
            reduced.emulate_media(reduced_motion="reduce")
            reduced.add_init_script(FAKE_BRIDGE)
            reduced.goto(with_intro_skipped(base + "/"), wait_until="load")
            reduced.wait_for_selector(".user", timeout=5000)
            burst = reduced.evaluate(STARDUST_AT, ["#tab-cards", 0, 0])
            check("stardust.reduced_motion_skips_burst",
                  burst is not None and burst["count"] == 0, str(burst))
            reduced.close()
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
