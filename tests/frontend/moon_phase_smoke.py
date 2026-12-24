"""本地 smoke：首页月相渲染（真实月相、路径同步与裁剪）与日期切换。

运行：python tests/frontend/moon_phase_smoke.py [view_dir]
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

DEFAULT_VIEW_DIR = Path(__file__).resolve().parents[2] / "views" / "star-feather"

SET_TIME = r"""
((iso) => {
  if (!window.__RealDate) window.__RealDate = window.Date;
  const RealDate = window.__RealDate;
  const target = new RealDate(iso).getTime();
  const offset = target - RealDate.now();
  window.Date = class extends RealDate {
    constructor(...args) { if (args.length === 0) super(RealDate.now() + offset); else super(...args); }
    static now() { return RealDate.now() + offset; }
  };
  document.dispatchEvent(new Event("visibilitychange"));
})
"""

READ_STATE = r"""() => {
  const moon = document.querySelector('.hero-moon');
  const paths = [...document.querySelectorAll(
    '.moon-illumination-path, .moon-lit-clip-path, .moon-rim-path')];
  return {
    role: moon && moon.getAttribute('role'),
    aria: moon && moon.getAttribute('aria-label'),
    phaseKey: moon && moon.dataset.phase,
    waxing: moon && moon.dataset.waxing,
    name: document.querySelector('#moon-phase-name')?.textContent || '',
    illumination: document.querySelector('#moon-illumination')?.textContent || '',
    date: document.querySelector('#moon-phase-date')?.textContent || '',
    paths: paths.map((p) => p.getAttribute('d')),
    glow: moon ? moon.style.getPropertyValue('--moon-glow') : '',
    aura: moon ? moon.style.getPropertyValue('--moon-aura-opacity') : '',
    craters: document.querySelectorAll('.moon-crater').length,
    detailClip: document.querySelector('.moon-surface-detail')?.getAttribute('clip-path') || '',
  };
}"""


def main():
    view_dir = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_VIEW_DIR
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP: playwright not installed")
        return 2
    from _browser import launch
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
            page.goto(base + "/?intro=skip", wait_until="load")
            page.wait_for_function(
                "document.querySelector('#moon-phase-name')?.textContent !== '月相计算中'",
                timeout=5000,
            )
            today = page.evaluate(READ_STATE)
            check("moon.role_img", today["role"] == "img", str(today))
            check("moon.aria_label", today["aria"].startswith("今日月相：") and "月面照明约" in today["aria"], str(today))
            check("moon.caption_rendered",
                  today["name"] and today["illumination"].startswith("照明约 ")
                  and today["date"].startswith("本地日期 · "), str(today))
            check("moon.three_paths_in_sync",
                  len(today["paths"]) == 3 and all(today["paths"])
                  and len(set(today["paths"])) == 1, str(today["paths"]))
            check("moon.surface_detail_clipped",
                  today["craters"] == 5 and today["detailClip"] == "url(#moon-lit-clip)", str(today))

            page.evaluate(SET_TIME, "2026-12-24T09:28:00+08:00")
            full = page.evaluate(READ_STATE)
            check("moon.full_moon",
                  full["name"] == "满月" and full["phaseKey"] == "full"
                  and full["illumination"] == "照明约 100.0%", str(full))
            check("moon.full_paths_in_sync",
                  len(full["paths"]) == 3 and len(set(full["paths"])) == 1, str(full["paths"]))

            page.evaluate(SET_TIME, "2027-01-08T04:26:00+08:00")
            new = page.evaluate(READ_STATE)
            check("moon.new_moon",
                  new["name"] == "新月" and new["phaseKey"] == "new"
                  and new["illumination"] == "照明约 0.0%", str(new))
            check("moon.new_and_full_paths_differ",
                  new["paths"][0] != full["paths"][0], str(new["paths"][0]))
            check("moon.paths_follow_phase",
                  len(new["paths"]) == 3 and len(set(new["paths"])) == 1, str(new["paths"]))

            page.evaluate(SET_TIME, "2026-12-17T13:42:00+08:00")
            quarter = page.evaluate(READ_STATE)
            check("moon.first_quarter",
                  quarter["name"] == "上弦月" and quarter["phaseKey"] == "first-quarter"
                  and quarter["waxing"] == "true"
                  and quarter["illumination"] == "照明约 50.0%", str(quarter))
            check("moon.quarter_paths_in_sync",
                  len(quarter["paths"]) == 3 and len(set(quarter["paths"])) == 1
                  and quarter["paths"][0] not in (full["paths"][0], new["paths"][0]),
                  str(quarter["paths"]))

            def glow_value(state):
                return float(state["glow"].replace("px", "") or 0)

            check("moon.glow_tracks_illumination",
                  glow_value(new) < glow_value(quarter) < glow_value(full)
                  and float(new["aura"]) < float(quarter["aura"]) < float(full["aura"]), str([new, quarter, full]))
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
