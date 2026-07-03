import os
import logging

logger = logging.getLogger("workday_extractor.auth")

class AuthManager:
    def __init__(self, browser_manager):
        self.browser_manager = browser_manager
        self.username = os.getenv("WORKDAY_USERNAME")
        self.password = os.getenv("WORKDAY_PASSWORD")
        self.login_url = "https://wd2-impl-identity.workday.com/wday/authgwy/accenture_dpt3/upc/login"
        self.home_url = "https://impl.workday.com/accenture_dpt3/d/home.htmld"

    def check_login_status(self, page) -> bool:
        try:
            page.goto(self.home_url, timeout=15000)
            page.wait_for_load_state("networkidle", timeout=15000)
            if "authgwy" in page.url or "login" in page.url:
                return False
            return page.locator('[data-automation-id="globalSearchInput"]').count() > 0
        except Exception:
            return False

    def login(self, page):
        if not self.username or not self.password:
            raise ValueError("WORKDAY_USERNAME and WORKDAY_PASSWORD env variables are required.")
        page.goto(self.login_url)
        page.fill('input[name="username"]', self.username)
        page.fill('input[name="password"]', self.password)
        page.click('button[type="submit"]')
        page.wait_for_selector('[data-automation-id="globalSearchInput"]', timeout=30000)

    def ensure_authenticated(self, context, page):
        if self.check_login_status(page):
            logger.info("Reusing existing Workday session.")
            return True
        logger.info("Logging in to Workday...")
        self.login(page)
        self.browser_manager.save_session(context)
        return True
