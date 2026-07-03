import os
import logging
from playwright.sync_api import sync_playwright

logger = logging.getLogger("workday_extractor.browser")

class BrowserManager:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.headless = os.getenv("PLAYWRIGHT_HEADLESS", "True").lower() in ("true", "1")
        self.session_file = os.getenv("SESSION_FILE_PATH", "session.json")

    def __enter__(self):
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=self.headless)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()

    def create_context(self):
        session_path = os.path.abspath(self.session_file)
        if os.path.exists(session_path):
            logger.info(f"Loading session state from: {session_path}")
            return self.browser.new_context(storage_state=session_path)
        logger.info("Creating fresh context.")
        return self.browser.new_context()

    def save_session(self, context):
        session_path = os.path.abspath(self.session_file)
        context.storage_state(path=session_path)
        logger.info(f"Session saved to: {session_path}")
