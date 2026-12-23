"""本地 smoke：插件页与宿主 bridge 的连接契约。

运行：
    python tests/frontend/host_contract_smoke.py

不依赖 AstrBot：在页面加载前注入假 bridge，覆盖四种场景：
- ready：正常握手，数据可见；
- timeout：bridge 存在但 ready 永不返回，3 秒后进入 degraded（空数据 + 错误条）；
- late：ready 在超时之后才返回，页面应从 degraded 自动恢复到 connected；
- light：宿主 data-theme=light，页面仍保持深色（color-scheme: dark）。

需要本机安装 Playwright 与 Edge；缺少依赖时返回 2，不静默通过。
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

DEFAULT_VIEW_DIR = Path(__file__).resolve().parents[2] / "views" / "star-feather"

FAKE_BRIDGE = r"""
(() => {
  const scenario = new URLSearchParams(location.search).get("host") || "ready";
  let resolved = false;
  let resolveReady = null;
  const ready = new Promise((resolve) => { resolveReady = resolve; });
  const markReady = () => { resolved = true; resolveReady(); };

  if (scenario === "ready" || scenario === "light" || scenario === "hang"
      || scenario === "drop" || scenario === "slowdaily"
      || scenario === "slowcards") {
    setTimeout(markReady, 50);
  }
  if (scenario === "late") window.__resolveReady = markReady;
  if (scenario === "drop") {
    setTimeout(() => { window.__starFeatherBridge = window.AstrBotPluginView; }, 0);
    setTimeout(() => { delete window.AstrBotPluginView; }, 1500);
  }
  if (scenario === "slowcards") {
    setTimeout(() => { delete window.AstrBotPluginView; }, 400);
  }
  if (scenario === "light") {
    const applyTheme = () => {
      if (document.documentElement) {
        document.documentElement.setAttribute("data-theme", "light");
      }
    };
    if (document.documentElement) applyTheme();
    else document.addEventListener("DOMContentLoaded", applyTheme, { once: true });
  }

  const records = {
    "overview": {
      version: "9.9.9", date: "20261121", users: 1, with_spirit: 0,
      stale: 0, topics: 1,
      settings: { enable_ai: false, spirit_line: false, structure_check: "loose",
                  persona: "off", send_mode: "plain", daily_card: true },
    },
    "daily/list": {
      date: "20261121",
      items: [{
        uid: "test:1", card_id: "major_00", card_cn: "愚者", upright: true,
        spirit: "", topics: 1, stale: false,
      }],
      indexed_total: 1, shown: 1, truncated: false,
    },
    "daily/detail": {
      uid: "test:1", date: "20261121",
      card: { id: "major_00", cn: "愚者", suit: "major", num: "0" },
      upright: true, stale: false, persona: "off", spirit: "",
      topics: [{ topic: "测试主题", text: "测试解读" }],
    },
    "cards": { items: [{
      id: "major_00", cn: "愚者", en: "The Fool", suit: "major", num: "0",
      theme: "未知、启程与信任",
      up_core: "带着赤子之心迈入未知，信任直觉也保持基本警觉",
      down_core: "准备不足、冲动冒险，或用自由逃避现实与责任",
      up_keywords: ["新的开始", "冒险", "信任直觉"],
      down_keywords: ["冲动冒险", "缺乏规划", "逃避现实"],
    }] },
    "card-detail": {
      id: "major_00", cn: "愚者", en: "The Fool", suit: "major", num: "0",
      up: { keywords: ["新的开始", "冒险", "信任直觉"] },
      down: { keywords: ["冲动冒险", "缺乏规划", "逃避现实"] },
      knowledge: {
        arcana_type: "major", suit: null, card_number: "0",
        theme: "未知、启程与信任", imagery: ["悬崖", "白玫瑰", "小狗", "行囊"],
        up: { core: "带着赤子之心迈入未知，信任直觉也保持基本警觉",
          facets: { "感情": "新的关系阶段或一次坦白的尝试",
            "事业": "新方向或新项目的起点，先试水",
            "成长": "放下过度准备，先迈出第一步" } },
        down: { core: "准备不足、冲动冒险，或用自由逃避现实与责任",
          energy: "过度", facets: { "成长": "把逃避包装成自由，需要落地计划" } },
      },
    },
    "card-image": { mime: "image/png", base64: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p7sAAAAASUVORK5CYII=" },
    "spreads": {
      items: [{
        name: "羽签", scenario: "测试牌阵",
        positions: [{ name: "当下", meaning: "此刻" }],
      }],
    },
  };

  window.AstrBotPluginView = {
    ready: () => ready,
    t: (_key, fallback) => fallback,
    apiGet: async (endpoint) => {
      if (!resolved) throw new Error("bridge not ready");
      if (scenario === "hang") return new Promise(() => {});
      const slow = (scenario === "slowdaily"
        && (endpoint === "overview" || endpoint.startsWith("daily/")))
        || (scenario === "slowcards" && endpoint === "cards");
      if (slow) await new Promise((resolve) => setTimeout(resolve, 1500));
      if (!(endpoint in records)) throw new Error("unknown endpoint " + endpoint);
      return records[endpoint];
    },
    apiPost: async () => ({}),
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
    if not view_dir.is_dir():
        print("SKIP: view dir not found: " + str(view_dir))
        return 2

    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(view_dir))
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
            page.goto(with_intro_skipped(base + "/?host=ready"), wait_until="load")
            page.wait_for_selector(".user", timeout=5000)
            check("ready.banner", page.locator("#connection-banner").is_hidden())
            check("ready.user", page.locator(".user").count() == 1)
            check("ready.stats", "1" in page.locator("#stats").inner_text())
            check(
                "ready.title",
                page.locator("#heading").inner_text() == "星羽塔罗 · 月相秘典",
            )
            check(
                "ready.canvas",
                page.evaluate("document.querySelector('#environment-canvas').width > 0"),
            )
            page.close()

            page = browser.new_page(viewport={"width": 1180, "height": 900})
            page.add_init_script(FAKE_BRIDGE)
            page.goto(with_intro_skipped(base + "/?host=timeout"), wait_until="load")
            page.wait_for_timeout(3400)
            check(
                "timeout.banner",
                page.locator("#connection-banner").is_visible(),
            )
            check(
                "timeout.message",
                "超时" in page.locator("#connection-text").inner_text(),
            )
            check(
                "timeout.no_demo",
                "webchat:10001" not in page.content(),
            )
            check(
                "timeout.empty",
                "连接 AstrBot 后显示今日牌运"
                in page.locator("#daily-list").inner_text(),
            )
            check(
                "timeout.canvas",
                page.evaluate("document.querySelector('#environment-canvas').width > 0"),
            )
            check(
                "timeout.retry",
                page.locator("#connection-retry").is_enabled(),
            )
            page.close()

            page = browser.new_page(viewport={"width": 1180, "height": 900})
            page.add_init_script(FAKE_BRIDGE)
            page.goto(with_intro_skipped(base + "/?host=late"), wait_until="load")
            page.wait_for_timeout(3400)
            check(
                "late.degraded_first",
                page.locator("#connection-banner").is_visible(),
            )
            page.click('.tab[data-tab="cards"]')
            page.wait_for_timeout(200)
            check("late.panel_empty", page.locator(".card-cell").count() == 0)
            page.evaluate("window.__resolveReady()")
            page.wait_for_function(
                "document.querySelector('#connection-banner')"
                ".classList.contains('hidden')",
                timeout=5000,
            )
            page.wait_for_selector(".user", state="attached", timeout=5000)
            page.wait_for_selector(".card-cell", timeout=5000)
            check(
                "late.recovered",
                page.locator("#connection-banner").is_hidden()
                and page.locator(".user").count() == 1
                and page.locator(".card-cell").count() == 1,
            )
            page.close()

            page = browser.new_page(viewport={"width": 1180, "height": 900})
            page.add_init_script(FAKE_BRIDGE)
            page.goto(with_intro_skipped(base + "/?host=light"), wait_until="load")
            page.wait_for_timeout(1000)
            check(
                "light.data_theme",
                page.evaluate(
                    "document.documentElement.getAttribute('data-theme')") == "light",
            )
            check(
                "light.color_scheme",
                page.evaluate(
                    "getComputedStyle(document.documentElement).colorScheme")
                == "dark",
            )
            check(
                "light.background",
                page.evaluate(
                    "getComputedStyle(document.documentElement).backgroundColor")
                != "rgb(255, 255, 255)",
            )
            check("light.banner", page.locator("#connection-banner").is_hidden())
            page.close()

            page = browser.new_page(viewport={"width": 1180, "height": 900})
            page.add_init_script(FAKE_BRIDGE)
            page.goto(with_intro_skipped(base + "/?host=hang"), wait_until="load")
            page.wait_for_timeout(500)
            message = page.evaluate(
                "async () => {"
                "  const mod = await import('/feathers/api.js');"
                "  try {"
                "    await mod.apiGet('overview', {}, { timeoutMs: 100 });"
                "    return 'resolved';"
                "  } catch (error) {"
                "    return error.message;"
                "  }"
                "}"
            )
            check("hang.timeout", "请求超时" in message)
            page.close()

            page = browser.new_page(viewport={"width": 1180, "height": 900})
            page.add_init_script(FAKE_BRIDGE)
            page.goto(with_intro_skipped(base + "/?host=drop"), wait_until="load")
            page.wait_for_selector(".user", timeout=5000)
            page.wait_for_timeout(1800)
            page.click("#refresh")
            page.wait_for_timeout(300)
            check("drop.banner", page.locator("#connection-banner").is_visible())
            check("drop.cleared", page.locator(".user").count() == 0)
            check(
                "drop.empty",
                "连接 AstrBot 后显示今日牌运"
                in page.locator("#daily-list").inner_text(),
            )
            page.evaluate("window.AstrBotPluginView = window.__starFeatherBridge")
            page.click("#connection-retry")
            page.wait_for_selector(".user", timeout=5000)
            check(
                "drop.recovered",
                page.locator("#connection-banner").is_hidden()
                and page.locator(".user").count() == 1,
            )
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
    sys.exit(main())
