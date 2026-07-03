import logging
import time

logger = logging.getLogger("workday_extractor.tasks")

class BaseAutomationTask:
    def __init__(self, browser_manager, context, page):
        self.browser_manager = browser_manager
        self.context = context
        self.page = page

class NavigateToReportTask(BaseAutomationTask):
    def execute(self, url: str):
        logger.info(f"Navigating to report URL: {url}")
        self.page.goto(url)
        self.page.wait_for_load_state("domcontentloaded")

class WaitForReportLoadTask(BaseAutomationTask):
    def execute(self, timeout: float = 30000):
        logger.info("Waiting for report page to load...")
        self.page.wait_for_load_state("networkidle", timeout=timeout)
        
        # Check and wait for standard loading indicator to hide
        for selector in ['[role="progressbar"]', '.wd-loading-overlay', 'text="Loading..."']:
            try:
                locator = self.page.locator(selector)
                if locator.count() > 0:
                    locator.first.wait_for(state="hidden", timeout=10000)
            except Exception:
                pass
        time.sleep(2)

class GetReportNameTask(BaseAutomationTask):
    def execute(self) -> str:
        logger.info("Extracting report name...")
        
        # 1. Try standard Workday title automation ID
        try:
            title_el = self.page.locator('[data-automation-id="pageHeaderTitle"]')
            if title_el.count() > 0:
                name = title_el.first.inner_text().strip()
                if name:
                    return name
        except Exception:
            pass

        # 2. Try parsing body text relative to header text
        try:
            body_text = self.page.locator('body').inner_text()
            lines = [line.strip() for line in body_text.split('\n') if line.strip()]
            for i, line in enumerate(lines):
                if "View Custom Report" in line and i + 1 < len(lines):
                    candidate = lines[i + 1]
                    if candidate not in ["Report Name", "Report Type", "Data Source"]:
                        return candidate
        except Exception:
            pass

        # 3. Fallback to clean browser page title
        return self.page.title().replace(" - Workday", "").strip()


class GetReportMetadataTask(BaseAutomationTask):
    """
    Extracts the Workday custom report "definition" metadata block shown
    at the top of the "View Custom Report" page:
        Report Name, Report Type, Data Source, Data Source Filter,
        Data Source Type, Primary Business Object

    Strategy:
      1. Try known data-automation-id selectors first (fast + reliable
         when Workday renders these as discrete fields).
      2. Fall back to label/value text-pair parsing of the page body,
         the same technique GetReportNameTask uses as its fallback.
         This works because Workday renders each of these as a plain
         "Label" line immediately followed by its "Value" line/link.

    Returns a dict with normalized keys:
        report_name, report_type, data_source, source_filter,
        source_type, primary_business_object
    """

    # Exact label text as it appears on the Workday page, mapped to the
    # normalized output key we want to return.
    LABEL_TO_KEY = {
        "Report Name": "report_name",
        "Report Type": "report_type",
        "Data Source": "data_source",
        "Data Source Filter": "source_filter",
        "Data Source Type": "source_type",
        "Primary Business Object": "primary_business_object",
    }

    # Known Workday data-automation-id values, where available.
    FIELD_AUTOMATION_IDS = {
        "Report Name": "pageHeaderTitle",
    }

    def execute(self) -> dict:
        logger.info("Extracting report definition metadata...")
        metadata = {key: "" for key in self.LABEL_TO_KEY.values()}

        # 1. Automation-id based lookups (most reliable when present)
        for label, automation_id in self.FIELD_AUTOMATION_IDS.items():
            try:
                el = self.page.locator(f'[data-automation-id="{automation_id}"]')
                if el.count() > 0:
                    value = el.first.inner_text().strip()
                    if value:
                        metadata[self.LABEL_TO_KEY[label]] = value
            except Exception:
                pass

        # 2. Label/value text-pair fallback for any fields still empty
        still_missing = [label for label, key in self.LABEL_TO_KEY.items() if not metadata[key]]
        if still_missing:
            try:
                body_text = self.page.locator('body').inner_text()
                lines = [line.strip() for line in body_text.split('\n') if line.strip()]
                label_set = set(self.LABEL_TO_KEY.keys())
                for i, line in enumerate(lines):
                    if line in label_set and i + 1 < len(lines):
                        candidate = lines[i + 1]
                        # Guard against two labels appearing back-to-back
                        # (which would mean the first field's value is empty)
                        if candidate not in label_set:
                            key = self.LABEL_TO_KEY[line]
                            if not metadata[key]:
                                metadata[key] = candidate
            except Exception:
                pass

        return metadata


class GetReportFieldsTask(BaseAutomationTask):
    """
    Extracts the list of report fields/columns from the "Columns" tab grid,
    which Workday renders with headers like:
        Business Object | Field | Column Heading Override XML Alias | Format | Options

    The grid data itself arrives over the network as JSON (captured by the
    response listener in app.py) and is pre-parsed into
    {"columns": [...header labels...], "data": [...row dicts...]} by
    parse_workday_grid(). This task's job is just to pick out, from a list
    of already-parsed grids, the one that is actually the Columns grid, and
    read the "Field" (and "Business Object") value out of every row -- NOT
    the header labels themselves.
    """

    @staticmethod
    def find_fields_grid(grids: list) -> dict | None:
        for grid in grids:
            columns = grid.get("columns", [])
            if "Field" in columns:
                return grid
        return None

    @classmethod
    def execute_from_grids(cls, grids: list) -> list:
        fields_grid = cls.find_fields_grid(grids)
        if not fields_grid:
            return []

        field_rows = []
        seen = set()
        for row in fields_grid.get("data", []):
            field_name = (row.get("Field") or "").strip()
            if not field_name or field_name in seen:
                continue
            seen.add(field_name)
            field_rows.append({
                "business_object": (row.get("Business Object") or "").strip(),
                "field": field_name,
            })
        return field_rows
