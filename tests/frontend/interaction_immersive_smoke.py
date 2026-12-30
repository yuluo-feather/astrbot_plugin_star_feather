"""本地 smoke：星尘点击反馈与牌义弹窗「沉浸阅读」。

运行：python tests/frontend/interaction_immersive_smoke.py [view_dir]
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

DEFAULT_VIEW_DIR = Path(__file__).resolve().parents[2] / "views" / "star-feather"

RIPPLE_SPY = r"""
(() => {
  window.__rippleDraws = 0;
  const proto = CanvasRenderingContext2D.prototype;
  for (const name of ["fill", "stroke", "arc", "drawImage"]) {
    const original = proto[name];
    proto[name] = function (...args) {
      if (this.canvas && this.canvas.id === "ripple-canvas") window.__rippleDraws += 1;
      return original.apply(this, args);
    };
  }
})()
"""

RIPPLE_AT = r"""
(([selector, button = 0, forceDisabled = false, waitMs = 1500]) => {
  const target = document.querySelector(selector);
  if (!target) return null;
  if (forceDisabled) target.disabled = true;
  const r = target.getBoundingClientRect();
  window.__rippleDraws = 0;
  target.dispatchEvent(new PointerEvent("pointerdown", {
    bubbles: true, cancelable: true, button,
    clientX: r.left + r.width / 2, clientY: r.top + r.height / 2,
  }));
  const started = performance.now();
  return new Promise((resolve) => {
    const done = () => {
      const canvas = document.querySelector("#ripple-canvas");
      resolve({
        count: window.__rippleDraws,
        canvas: Boolean(canvas),
        ariaHidden: canvas ? canvas.getAttribute("aria-hidden") : null,
        bodyCursor: getComputedStyle(document.body).cursor,
      });
    };
    const poll = () => {
      if (window.__rippleDraws > 0 || performance.now() - started >= waitMs) done();
      else window.setTimeout(poll, 40);
    };
    poll();
  });
})
"""

IMMERSIVE_STATE = r"""() => {
  const modal = document.querySelector('#card-modal');
  const panel = modal.querySelector('.modal-panel');
  const button = document.querySelector('#card-immersive');
  const tools = modal.querySelector('.modal-tools');
  const close = document.querySelector('#card-modal-close');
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
    panelAnimation: getComputedStyle(panel).animationName,
    panelAnimations: panel.getAnimations().map(a => a.animationName || ''),
    toolsPosition: getComputedStyle(tools).position,
    closeRightInset: Math.round((rect.right - close.getBoundingClientRect().right) * 10) / 10,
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
            page.add_init_script(RIPPLE_SPY)
            page.goto(with_intro_skipped(base + "/"), wait_until="load")
            page.wait_for_selector(".user", timeout=5000)
            page.wait_for_timeout(200)

            burst = page.evaluate(RIPPLE_AT, ["#tab-cards", 0, False])
            check("ripple.canvas_present",
                  burst and burst["canvas"] and burst["ariaHidden"] == "true", str(burst))
            check("ripple.emitted_on_click", burst and burst["count"] > 0, str(burst))
            check("ripple.no_custom_cursor",
                  burst and burst["bodyCursor"] == "auto", str(burst))
            page.wait_for_timeout(1100)

            right_click = page.evaluate(RIPPLE_AT, ["#tab-cards", 2, False, 300])
            check("ripple.ignores_non_left_button",
                  right_click is not None and right_click["count"] == 0, str(right_click))
            disabled = page.evaluate(RIPPLE_AT, ["#preview-ai", 0, True, 300])
            check("ripple.ignores_disabled",
                  disabled is not None and disabled["count"] == 0, str(disabled))
            textarea = page.evaluate(RIPPLE_AT, ["#preview-question", 0, False, 300])
            check("ripple.ignores_text_input",
                  textarea is not None and textarea["count"] == 0, str(textarea))

            ritual = page.evaluate(RIPPLE_AT, ["#preview-draw", 0, False])
            check("ripple.ritual_emitted", ritual and ritual["count"] > 0, str(ritual))
            page.wait_for_timeout(1100)

            page.click("#tab-cards")
            page.wait_for_selector(".card-cell", timeout=5000)
            card_burst = page.evaluate(RIPPLE_AT, [".card-cell", 0, False])
            check("ripple.card_emitted", card_burst and card_burst["count"] > 0, str(card_burst))
            page.wait_for_timeout(1100)

            page.click(".card-cell")
            page.wait_for_selector("#card-modal:not(.hidden)", timeout=2000)
            page.wait_for_function(
                "document.querySelector('#card-modal-name').textContent === '愚者'", timeout=3000)
            page.wait_for_selector("#card-orient button[data-upright='1']:not([disabled])", timeout=3000)
            page.wait_for_timeout(380)

            initial = page.evaluate(IMMERSIVE_STATE)
            check("immersive.starts_off",
                  initial["open"] and not initial["modalImmersive"]
                  and not initial["panelImmersive"]
                  and initial["pressed"] == "false"
                  and initial["text"] == "沉浸阅读", str(initial))
            check("modal.close_button_keeps_original_inset",
                  10 <= initial["closeRightInset"] <= 15, str(initial))
            check("modal.settled_disables_pop_replay",
                  initial["panelAnimation"] == "none"
                  and "modal-pop" not in initial["panelAnimations"], str(initial))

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
            check("immersive.tools_pinned",
                  active["toolsPosition"] == "fixed"
                  and "immersive-arrive" in active["panelAnimation"], str(active))

            page.click("#card-orient button[data-upright='0']")
            shift = page.evaluate(IMMERSIVE_STATE)
            check("immersive.orientation_shift_animates",
                  shift["panelAnimation"] == "arcana-modal-shift", str(shift))
            page.wait_for_timeout(650)

            page.keyboard.press("Escape")
            after_escape = page.evaluate(IMMERSIVE_STATE)
            check("immersive.escape_exits_immersive_first",
                  after_escape["open"] and not after_escape["panelImmersive"]
                  and after_escape["pressed"] == "false"
                  and after_escape["text"] == "沉浸阅读"
                  and after_escape["active"] == "card-immersive", str(after_escape))
            check("immersive.exit_does_not_replay_pop",
                  after_escape["panelAnimation"] == "none"
                  and "modal-pop" not in after_escape["panelAnimations"], str(after_escape))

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
            reduced.add_init_script(RIPPLE_SPY)
            reduced.goto(with_intro_skipped(base + "/"), wait_until="load")
            reduced.wait_for_selector(".user", timeout=5000)
            reduced.wait_for_timeout(200)
            burst = reduced.evaluate(RIPPLE_AT, ["#tab-cards", 0, False, 300])
            check("ripple.reduced_motion_skips_draw",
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
