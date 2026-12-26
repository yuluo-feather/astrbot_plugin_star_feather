"""本地 smoke：抽牌仪式结果牌可点击 / 键盘打开牌义详情，并沿用抽到的正逆位。

运行：python tests/frontend/preview_card_detail_smoke.py [view_dir]
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

DEFAULT_VIEW_DIR = Path(__file__).resolve().parents[2] / "views" / "star-feather"

FAKE_BRIDGE = r"""
(() => {
  const px = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
  const meta = {
    major_00: ["愚者", "The Fool", "0"],
    major_01: ["魔术师", "The Magician", "1"],
    major_02: ["女祭司", "The High Priestess", "2"],
  };
  const pick = (id, upright) => {
    const [cn, en, num] = meta[id];
    return { id, cn, en, suit: "major", num, upright,
      keywords: [upright ? "正位词" : "逆位词"], what: "牌义", advice: "建议", energy: upright ? "" : "阻滞" };
  };
  const detail = (id) => {
    const [cn, en, num] = meta[id];
    return {
      id, cn, en, suit: "major", num,
      up: { keywords: ["开始"], what: "测试", how: "测试" },
      down: { keywords: ["冲动"], what: "测试", turn: "测试", energy: "测试" },
      knowledge: {
        arcana_type: "major", suit: null, card_number: num,
        theme: "未知、启程与信任", imagery: ["悬崖"],
        up: { core: "正位核心释义", facets: { "成长": "测试" } },
        down: { core: "逆位核心释义", energy: "过度", facets: { "成长": "测试" } },
      },
    };
  };
  const records = {
    "overview": {
      version: "9.9.9", date: "20261121", users: 1, with_spirit: 0,
      stale: 0, topics: 1,
      settings: { enable_ai: false, spirit_line: false, structure_check: "loose",
                  persona: "off", send_mode: "plain", daily_card: true },
    },
    "daily/list": {
      date: "20261121",
      items: [{ uid: "u1", card_id: "major_00", card_cn: "愚者", upright: true,
                spirit: "", topics: 1, stale: false }],
      indexed_total: 1, shown: 1, truncated: false,
    },
    "daily/detail": {
      uid: "u1", date: "20261121", card: { id: "major_00", cn: "愚者", suit: "major", num: "0" },
      upright: true, stale: false, persona: "off", spirit: "",
      topics: [{ topic: "测试", text: "测试解读" }],
    },
    "spreads": {
      items: [
        { name: "羽时三刻", scenario: "测试", positions: [
          { name: "过去", meaning: "" }, { name: "现在", meaning: "" }, { name: "未来", meaning: "" }] },
      ],
    },
  };
  let failNextCardDetail = false;
  window.__failNextCardDetailOnce = () => { failNextCardDetail = true; };
  window.AstrBotPluginView = {
    ready: async () => {},
    t: (_key, fallback) => fallback,
    apiGet: async (endpoint, params) => {
      if (endpoint === "card-detail") {
        if (failNextCardDetail) { failNextCardDetail = false; throw new Error("模拟详情读取失败"); }
        return detail(params.id);
      }
      if (endpoint === "card-image") return { mime: "image/png", base64: px };
      if (endpoint in records) return records[endpoint];
      throw new Error("unknown endpoint " + endpoint);
    },
    apiPost: async (endpoint) => {
      if (endpoint === "preview/draw") {
        return {
          spread: "羽时三刻", question: "测试问题",
          positions: ["过去", "现在", "未来"],
          picks: [pick("major_00", true), pick("major_01", false), pick("major_02", true)],
        };
      }
      throw new Error("not used: " + endpoint);
    },
  };
})();
"""

DETAIL_STATE = r"""() => {
  const modal = document.querySelector('#card-modal');
  const upright = document.querySelector('#card-orient button[data-upright="1"]');
  const reversed = document.querySelector('#card-orient button[data-upright="0"]');
  return {
    open: !modal.classList.contains('hidden'),
    name: document.querySelector('#card-modal-name').textContent,
    uprightPressed: upright.getAttribute('aria-pressed'),
    reversedPressed: reversed.getAttribute('aria-pressed'),
    coreLabel: document.querySelector('.knowledge-core-head .knowledge-label')?.textContent || '',
    coreText: document.querySelector('.knowledge-core-text')?.textContent || '',
    activeClass: document.activeElement.className || '',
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
            page.click('.tab[data-tab="preview"]')
            page.wait_for_selector("#preview-spread[data-ready='1']", timeout=5000)
            page.select_option("#preview-spread", "羽时三刻")
            page.wait_for_function("!document.querySelector('#preview-draw').disabled", timeout=5000)
            page.click("#preview-draw")
            page.wait_for_selector("#preview-result .pick-card", timeout=5000)
            gated = page.evaluate("""() => {
              const card = document.querySelector('#preview-result .pick-card');
              const button = card && card.querySelector('.pick-open');
              return {
                hidden: card && card.getAttribute('aria-hidden'),
                disabled: button && button.disabled,
                title: button && button.getAttribute('title'),
                label: button && button.getAttribute('aria-label'),
                phase: document.querySelector('#preview-ritual').dataset.phase,
              };
            }""")
            check("preview.card_details_gated_until_reveal",
                  gated and gated["hidden"] == "true" and gated["disabled"] is True
                  and gated["label"] == "牌面尚未揭晓" and gated["phase"] != "revealed",
                  str(gated))
            page.wait_for_function(
                "document.querySelector('#preview-ritual').dataset.phase === 'revealed'", timeout=8000)

            cards = page.locator("#preview-result .pick-card")
            check("preview.three_pick_cards", cards.count() == 3, str(cards.count()))
            first = cards.nth(0)
            first_button = first.locator(".pick-open")
            check("preview.pick_card_keeps_article_semantics",
                  first.get_attribute("role") is None
                  and first.get_attribute("tabindex") is None
                  and first.get_attribute("aria-label") is None
                  and first.locator(".pick-title strong").inner_text() == "愚者",
                  str(first.evaluate("el => el.outerHTML.slice(0, 200)")))
            check("preview.pick_card_has_real_open_button",
                  first_button.count() == 1
                  and first_button.get_attribute("type") == "button"
                  and first_button.get_attribute("title") == "点击查看牌义详情"
                  and first_button.get_attribute("aria-label") == "查看愚者牌义详情（正位）",
                  str(first_button.evaluate("el => el.outerHTML")))
            check("preview.pick_card_hint",
                  first.locator(".pick-hint").inner_text() == "查看牌义 ↗")

            first.click()
            page.wait_for_selector("#card-modal:not(.hidden)", timeout=2000)
            page.wait_for_function(
                "document.querySelector('#card-modal-name').textContent === '愚者'", timeout=3000)
            upright_detail = page.evaluate(DETAIL_STATE)
            check("preview.click_opens_detail_upright",
                  upright_detail["open"] and upright_detail["name"] == "愚者"
                  and upright_detail["uprightPressed"] == "true"
                  and upright_detail["reversedPressed"] == "false"
                  and "UPRIGHT" in upright_detail["coreLabel"]
                  and upright_detail["coreText"] == "正位核心释义", str(upright_detail))

            page.keyboard.press("Escape")
            page.wait_for_function("document.querySelector('#card-modal').classList.contains('hidden')", timeout=2000)
            check("preview.close_returns_focus_to_card",
                  page.evaluate(
                      "Boolean(document.activeElement.closest('.pick-card'))"
                      " && document.activeElement.classList.contains('pick-open')"),
                  page.evaluate("document.activeElement.className || ''"))

            cards.nth(1).locator(".pick-open").focus()
            page.keyboard.press("Enter")
            page.wait_for_selector("#card-modal:not(.hidden)", timeout=2000)
            page.wait_for_function(
                "document.querySelector('#card-modal-name').textContent === '魔术师'", timeout=3000)
            reversed_detail = page.evaluate(DETAIL_STATE)
            check("preview.keyboard_enter_opens_reversed",
                  reversed_detail["open"] and reversed_detail["name"] == "魔术师"
                  and reversed_detail["uprightPressed"] == "false"
                  and reversed_detail["reversedPressed"] == "true"
                  and "REVERSED" in reversed_detail["coreLabel"]
                  and reversed_detail["coreText"] == "逆位核心释义", str(reversed_detail))
            page.keyboard.press("Escape")
            page.wait_for_function("document.querySelector('#card-modal').classList.contains('hidden')", timeout=2000)

            cards.nth(2).locator(".pick-open").focus()
            page.keyboard.press("Space")
            page.wait_for_selector("#card-modal:not(.hidden)", timeout=2000)
            page.wait_for_function(
                "document.querySelector('#card-modal-name').textContent === '女祭司'", timeout=3000)
            space_detail = page.evaluate(DETAIL_STATE)
            check("preview.keyboard_space_opens_detail",
                  space_detail["open"] and space_detail["name"] == "女祭司", str(space_detail))
            page.keyboard.press("Escape")
            page.wait_for_function(
                "document.querySelector('#card-modal').classList.contains('hidden')", timeout=2000)

            page.evaluate("window.__failNextCardDetailOnce()")
            cards.nth(1).locator(".pick-open").focus()
            page.keyboard.press("Enter")
            page.wait_for_selector("#card-modal:not(.hidden)", timeout=2000)
            page.wait_for_selector("#card-modal-body button.ghost", timeout=3000)
            page.click("#card-modal-body button.ghost")
            page.wait_for_function(
                "document.querySelector('.knowledge-core-text')?.textContent === '逆位核心释义'",
                timeout=3000)
            retry_detail = page.evaluate(DETAIL_STATE)
            check("preview.error_retry_keeps_reversed_orientation",
                  retry_detail["open"] and retry_detail["name"] == "魔术师"
                  and retry_detail["reversedPressed"] == "true"
                  and retry_detail["coreText"] == "逆位核心释义", str(retry_detail))
            page.keyboard.press("Escape")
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
