"""Exercise local account-mode BYOK, chat and install routes in Chromium."""
from pathlib import Path
import secrets
import shutil
import unittest
from unittest.mock import patch

import httpx
from playwright.sync_api import expect, sync_playwright
from tests import test_accounts, test_providers
from tests.test_providers import stream


class ConnectionFlow(unittest.TestCase):
    setUp = test_providers.ProviderTests.setUp
    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup

    def test_connect_use_reload_then_disconnect(self):
        errors = []
        with sync_playwright() as pw:
            executable = None if Path(pw.chromium.executable_path).is_file() else shutil.which("chromium")
            browser = pw.chromium.launch(executable_path=executable)
            page = browser.new_page(viewport={"width":390,"height":844},has_touch=True,reduced_motion="reduce")
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.set_default_timeout(7000)
            page.goto(self.origin)
            page.fill("[name=name]","Alex")
            page.fill("[name=email]","alex@example.org")
            page.fill("[name=password]",self.password)
            page.tap("button[type=submit]")
            page.wait_for_selector("#message:enabled")
            page.wait_for_function("() => (navigator.serviceWorker?.controller != null)")
            page.tap(".phone-tabs [aria-label=More]")
            page.get_by_role("button",name="Model & API",exact=True).tap()
            dialog = page.locator(".api-panel")
            key = secrets.token_urlsafe()
            dialog.locator("input").fill(key)
            models = {"data":[{"id":"gpt-4.1-mini"},{"id":"gpt-4.1"}]}
            with patch("backend.providers.httpx.get",return_value=httpx.Response(200,json=models)):
                dialog.get_by_text("Get models",exact=True).tap()
                dialog.get_by_label("OpenAI model").select_option("gpt-4.1-mini")
            dialog.get_by_text("Connect",exact=True).tap()
            expect(dialog).to_have_count(0)
            self.assertFalse(page.evaluate("k => [localStorage,sessionStorage].some(s=>JSON.stringify(s).includes(k))", key))
            page.fill("#message","What is the latest news?")
            link = dict(type="url_citation",url="https://example.org/news",title="News source")
            with stream({"type":"response.output_text.delta","delta":"Today's summary."},
                        {"type":"response.completed","response":{"output":[{"content":[{"annotations":[link]}]}]}}) as api:
                page.tap("#send")
                expect(page.locator(".message-sources a")).to_have_attribute("href",link["url"])
                self.assertEqual(api.call_args.kwargs["json"]["model"],"gpt-4.1-mini")
            page.set_viewport_size({"width":1440,"height":900})
            page.reload()
            page.wait_for_selector("#message:enabled")
            expect(page.locator("#composer-model-label")).to_have_text("gpt-4.1-mini")
            page.click("#composer-model-pill")
            page.get_by_role("button",name="Model & API settings",exact=True).click()
            dialog.get_by_text("Disconnect",exact=True).click()
            expect(dialog).to_have_count(0)
            self.assertFalse(self.accounts.providers.entries)
            page.goto(self.origin+"/?view=new")
            page.wait_for_selector("#message:enabled")
            page.click("#dot-mode-btn")
            page.wait_for_selector("#dot-intro")
            self.assertTrue(page.url.endswith("/?thread=dot"), page.url)
            page.reload()
            page.wait_for_selector("#dot-intro")
            for width,height in [(320,568),(375,812),(640,360),(768,1024),(844,390),(1024,768),(1440,900)]:
                page.set_viewport_size({"width":width,"height":height})
                page.wait_for_timeout(90)
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"),width)
                expect(page.locator("#dot-talk")).to_be_in_viewport()
            self.assertFalse(errors,errors)
            browser.close()
