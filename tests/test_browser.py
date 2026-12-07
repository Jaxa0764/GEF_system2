import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest
from playwright.sync_api import sync_playwright


@pytest.fixture
def browser_app(client):
    # Reuse the isolated, migrated database created by tests/conftest.py.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        env=os.environ.copy(),
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            if process.poll() is not None:
                pytest.fail("Uvicorn exited before the browser test started")
            try:
                with urllib.request.urlopen(base_url + "/health/ready", timeout=1) as response:
                    if response.status == 200:
                        break
            except (OSError, urllib.error.URLError):
                time.sleep(0.2)
        else:
            pytest.fail("GEF_system did not become ready for the browser test")
        yield base_url
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


@pytest.fixture
def page(browser_app):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context()
        # External tiles and Telegram scripts are not needed to test app flows.
        context.route("https://**/*", lambda route: route.abort())
        page = context.new_page()
        page.set_default_timeout(10000)
        yield page, browser_app
        context.close()
        browser.close()


def test_browser_registration_station_search_favorites_and_admin(page, station):
    browser_page, base_url = page
    browser_page.goto(base_url + "/", wait_until="domcontentloaded")
    browser_page.locator("#splash").wait_for(state="hidden")
    browser_page.locator('[data-page="profile"]').click()

    # Complete registration through the actual form.
    browser_page.locator('[data-auth="register"]').click()
    browser_page.locator('#auth-form [name="first_name"]').fill("Browser")
    browser_page.locator('#auth-form [name="last_name"]').fill("Tester")
    browser_page.locator('#auth-form [name="username"]').fill("browser_tester")
    browser_page.locator('#auth-form [name="password"]').fill("BrowserPass123!")
    browser_page.locator('#auth-form [name="confirm_password"]').fill("BrowserPass123!")
    browser_page.locator('#auth-form [name="confirmed"]').check()
    browser_page.locator("#auth-submit").click()
    browser_page.locator("#close-recovery").click()
    browser_page.locator("#account-button").wait_for()

    # Verify station search and favorite flow in the rendered UI.
    browser_page.locator('[data-page="home"]').click()
    browser_page.locator("#station-search").fill("Test Station")
    browser_page.locator('[data-station]').filter(has_text="Test Station").wait_for()
    card = browser_page.locator('[data-station]').filter(has_text="Test Station").first
    card.locator('[data-action="favorite"]').click()
    browser_page.locator("#favorite-count").filter(has_text="1").wait_for()
    browser_page.locator('[data-page="favorites"]').click()
    browser_page.locator("#favorites-content").get_by_text("Test Station").wait_for()

    # The seeded administrator account is used only in this isolated test DB.
    browser_page.locator('[data-page="profile"]').click()
    browser_page.locator("#logout").click()
    browser_page.locator('#auth-form [name="username"]').fill("tester_1")
    browser_page.locator('#auth-form [name="password"]').fill("StrongPass123!")
    browser_page.locator("#auth-submit").click()
    browser_page.locator("#admin-link").wait_for(state="visible")
    browser_page.locator("#admin-link").click()
    browser_page.locator("#page-admin").wait_for(state="visible")
    browser_page.locator('[data-admin-tab="users"]').click()
    browser_page.locator("#admin-content").wait_for()
    assert browser_page.locator("#page-admin").is_visible()
