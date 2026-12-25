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
    haloOpacity: parseFloat(getComputedStyle(document.querySelector('.moon-halo')).opacity),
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

            math = page.evaluate("""async () => {
              const { calculateMoonPhase } = await import('./feathers/moon-phase.mjs');
              const full = calculateMoonPhase(new Date('2026-12-24T01:28:00Z'));
              const first = calculateMoonPhase(new Date('2026-12-17T05:42:00Z'));
              const last = calculateMoonPhase(new Date('2026-12-30T18:59:00Z'));
              const fresh = calculateMoonPhase(new Date('2027-01-07T20:26:00Z'));
              const waning = calculateMoonPhase(new Date('2026-12-25T00:00:00Z'));
              return {
                full: [full.key, full.illuminationPercent, full.path],
                first: [first.key, first.illuminationPercent],
                last: [last.key, last.illuminationPercent],
                newMoon: [fresh.key, fresh.illuminationPercent, fresh.path],
                waning: [waning.key, waning.illuminationPercent, waning.waxing],
              };
            }""")
            check("moon.math_matches_known_dates",
                  math["full"][0] == "full" and math["full"][1] > 99.8
                  and math["first"][0] == "first-quarter" and abs(math["first"][1] - 50) < 0.1
                  and math["last"][0] == "last-quarter" and abs(math["last"][1] - 50) < 0.1
                  and math["newMoon"][0] == "new" and math["newMoon"][1] < 0.1
                  and math["waning"][0] == "waning-gibbous" and math["waning"][2] is False
                  and math["waning"][1] > 98, str(math))
            check("moon.math_paths_follow_phase",
                  math["newMoon"][2] != math["full"][2]
                  and math["newMoon"][2].startswith("M 50 0 A 50 50")
                  and math["full"][2].startswith("M 50 0 A 50 50"), str(math))

            page.evaluate(SET_TIME, "2026-12-24T09:28:00+08:00")
            full = page.evaluate(READ_STATE)
            check("moon.full_moon",
                  full["name"] == "满月" and full["phaseKey"] == "full"
                  and full["illumination"] == "照明约 100.0%", str(full))
            check("moon.full_paths_in_sync",
                  len(full["paths"]) == 3 and len(set(full["paths"])) == 1, str(full["paths"]))
            check("moon.full_halo_strong", full["haloOpacity"] > 0.8, str(full))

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
            check("moon.first_quarter_lit_on_right",
                  quarter["paths"][0].startswith("M 50 0 A 50 50 0 0 1 50 100"),
                  str(quarter["paths"][0]))

            page.evaluate(SET_TIME, "2026-12-31T02:59:00+08:00")
            last_quarter = page.evaluate(READ_STATE)
            check("moon.last_quarter",
                  last_quarter["name"] == "下弦月" and last_quarter["phaseKey"] == "last-quarter"
                  and last_quarter["waxing"] == "false"
                  and last_quarter["illumination"] == "照明约 50.0%", str(last_quarter))
            check("moon.last_quarter_lit_on_left",
                  len(last_quarter["paths"]) == 3 and len(set(last_quarter["paths"])) == 1
                  and last_quarter["paths"][0].startswith("M 50 0 A 50 50 0 0 0 50 100"),
                  str(last_quarter["paths"]))

            def glow_value(state):
                return float(state["glow"].replace("px", "") or 0)

            check("moon.glow_tracks_illumination",
                  glow_value(new) < glow_value(quarter) < glow_value(full)
                  and float(new["aura"]) < float(quarter["aura"]) < float(full["aura"]), str([new, quarter, full]))
            check("moon.halo_opacity_tracks_illumination",
                  new["haloOpacity"] < quarter["haloOpacity"] < full["haloOpacity"]
                  and abs(new["haloOpacity"] - float(new["aura"])) < 0.02
                  and abs(full["haloOpacity"] - float(full["aura"])) < 0.02,
                  str({"new": new["haloOpacity"], "quarter": quarter["haloOpacity"],
                       "full": full["haloOpacity"]}))

            page.wait_for_function(
                "document.querySelector('.moon-phase-caption').getAnimations()"
                ".every(a => a.playState === 'finished')", timeout=3000,
            )
            for width, height in ((320, 640), (375, 812), (900, 800), (1024, 800), (1180, 900)):
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(120)
                layout = page.evaluate("""() => {
                  const rect = (sel) => document.querySelector(sel).getBoundingClientRect();
                  const cap = rect('.moon-phase-caption');
                  const hero = rect('.page-hero');
                  const btn = rect('#hero-start');
                  const foot = rect('.hero-foot');
                  const overlap = (a, b) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left))
                    * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
                  const capStyle = getComputedStyle(document.querySelector('.moon-phase-caption'));
                  const strong = getComputedStyle(document.querySelector('.moon-phase-caption strong'));
                  const matrix = new DOMMatrixReadOnly(capStyle.transform);
                  return {
                    overlapBtn: Math.round(overlap(cap, btn)),
                    overlapFoot: Math.round(overlap(cap, foot)),
                    insideHero: cap.left >= hero.left - 1 && cap.right <= hero.right + 1,
                    opacity: parseFloat(capStyle.opacity),
                    scale: matrix.a,
                    fontPx: parseFloat(strong.fontSize),
                  };
                }""")
                ok = (layout["overlapBtn"] == 0 and layout["overlapFoot"] == 0
                      and layout["insideHero"] and layout["opacity"] >= 0.99
                      and abs(layout["scale"] - 1) < 0.01 and layout["fontPx"] >= 10)
                check("moon.caption_layout_%dx%d" % (width, height), ok, str(layout))

            page.emulate_media(reduced_motion="reduce")
            page.reload(wait_until="load")
            page.wait_for_function(
                "document.querySelector('#moon-phase-name')?.textContent !== '月相计算中'",
                timeout=5000,
            )
            orbit_rotate = page.evaluate(
                "getComputedStyle(document.querySelector('.moon-orbit')).rotate")
            check("moon.reduced_motion_keeps_orbit_tilt",
                  orbit_rotate.strip().startswith("-27"), orbit_rotate)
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
