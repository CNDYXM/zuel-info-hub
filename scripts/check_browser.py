"""浏览器可用性自检：在正式巡览前确认 Playwright 真能启动并渲染页面。

用法：
  python scripts/check_browser.py chrome    # GitHub 运行器预装的 Google Chrome
  python scripts/check_browser.py bundled   # Playwright 自带 Chromium
退出码 0 表示可用；任何启动/渲染异常均返回非零，供工作流自动切换回退。
"""

import asyncio
import sys


async def check(channel):
    from playwright.async_api import async_playwright

    options = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
    if channel != "bundled":
        options["channel"] = channel
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(**options)
        try:
            page = await browser.new_page()
            await page.set_content("<title>browser-ready</title><main>晓观潮浏览器自检</main>")
            if await page.title() != "browser-ready":
                raise RuntimeError("页面渲染自检失败")
            print(f"browser ready: {channel} {browser.version}", flush=True)
        finally:
            await browser.close()


if __name__ == "__main__":
    selected = sys.argv[1] if len(sys.argv) > 1 else "chrome"
    try:
        asyncio.run(check(selected))
    except Exception as exc:  # noqa: BLE001 - 用退出码通知工作流切换回退
        print(f"browser unavailable: {selected}: {type(exc).__name__}: {str(exc)[:300]}", file=sys.stderr, flush=True)
        sys.exit(1)
