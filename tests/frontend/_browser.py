"""前端 smoke 共用的浏览器启动。

本机优先用 Edge（与主人日常看到的一致）；CI 没装 Edge，就退回 Playwright
自带的 chromium。两边跑的是同一份脚本，差别只在浏览器。
"""
import shutil


def launch(playwright):
    try:
        return playwright.chromium.launch(channel="msedge", headless=True)
    except Exception:  # 没装 Edge 时 Playwright 直接抛 Error
        try:
            return playwright.chromium.launch(headless=True)
        except Exception:
            # Linux 开发容器有时预装系统 Chromium，但没有 Playwright 缓存浏览器。
            executable = shutil.which("chromium") or shutil.which("chromium-browser")
            if not executable:
                raise
            return playwright.chromium.launch(executable_path=executable, headless=True)


def with_intro_skipped(url):
    """Smoke 测试直达业务页面，不让品牌序幕遮挡被测控件。"""
    separator = "&" if "?" in url else "?"
    return url + separator + "intro=skip"
