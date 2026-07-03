import os
import logging
from logging.handlers import RotatingFileHandler
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
import io
import openpyxl
import json

# Load environment variables
load_dotenv()

# Setup logging
log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=log_format,
    handlers=[
        logging.StreamHandler(),
        RotatingFileHandler("app.log", maxBytes=5*1024*1024, backupCount=3)
    ]
)
logger = logging.getLogger("workday_extractor.app")

# Initialize FastAPI
app = FastAPI(
    title="Workday Custom Report Extractor",
    description="Advanced modular automation backend for Workday report extraction.",
    version="1.0.0"
)

# Ensure static files directory exists and mount it
static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")

def extract_urls_from_excel(file_bytes) -> list[str]:
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    urls = []
    for sheet in wb.worksheets:
        for row in sheet.iter_rows(values_only=True):
            for cell in row:
                if isinstance(cell, str) and cell.strip().startswith("https://"):
                    urls.append(cell.strip())
    return urls

def find_grids_in_json(data):
    grids = []
    if isinstance(data, dict):
        if data.get("widget") == "grid" and "columns" in data and "rows" in data:
            grids.append(data)
        for val in data.values():
            grids.extend(find_grids_in_json(val))
    elif isinstance(data, list):
        for item in data:
            grids.extend(find_grids_in_json(item))
    return grids

def parse_workday_grid(grid_json) -> dict:
    columns_raw = grid_json.get("columns", [])
    rows_raw = grid_json.get("rows", [])
    
    col_map = {}
    col_names = []
    for col in columns_raw:
        col_id = col.get("columnId")
        label = col.get("label")
        if col_id and label:
            col_map[col_id] = label
            col_names.append(label)
            
    parsed_rows = []
    for row in rows_raw:
        if not isinstance(row, dict):
            continue
        cells_map = row.get("cellsMap", {})
        parsed_row = {}
        for col_id, label in col_map.items():
            cell = cells_map.get(col_id, {}) if isinstance(cells_map, dict) else {}
            val = None
            if not isinstance(cell, dict):
                cell = {}
            if "value" in cell:
                val = cell["value"]
            elif "instances" in cell:
                instances = cell["instances"] or []
                texts = [inst.get("text") for inst in instances if isinstance(inst, dict) and inst.get("text")]
                val = ", ".join(texts)
            elif "text" in cell:
                val = cell["text"]
            parsed_row[label] = str(val) if val is not None else ""
        parsed_rows.append(parsed_row)
        
    return {
        "columns": col_names,
        "data": parsed_rows
    }

# Serve root dashboard
@app.get("/")
def read_root():
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return HTMLResponse("<h2>Frontend static files not ready yet. Please implement static/index.html</h2>")

# POST API to extract reports from Excel
@app.post("/api/extract")
def extract_report(file: UploadFile = File(...)):
    logger.info(f"Starting extraction request for Excel file: {file.filename}")
    
    # Check credentials
    username = os.getenv("WORKDAY_USERNAME")
    password = os.getenv("WORKDAY_PASSWORD")
    if not username or not password:
        logger.error("Authentication credentials are not configured in environment variables (.env file).")
        return {
            "status": "error",
            "message": "Server error: WORKDAY_USERNAME and WORKDAY_PASSWORD are not configured."
        }

    try:
        file_bytes = file.file.read()
        urls = extract_urls_from_excel(file_bytes)
    except Exception as e:
        logger.exception("Failed to read Excel file.")
        return {
            "status": "error",
            "message": f"Invalid Excel file format: {str(e)}"
        }

    if not urls:
        return {
            "status": "error",
            "message": "No Workday URLs starting with 'https://' found in the Excel file."
        }

    logger.info(f"Extracted {len(urls)} URLs to process: {urls}")

    # Import dependencies inside the endpoint to isolate browser execution
    from core.browser import BrowserManager
    from core.auth import AuthManager
    from core.tasks import NavigateToReportTask, WaitForReportLoadTask, GetReportMetadataTask, GetReportFieldsTask

    results = []

    try:
        with BrowserManager() as browser_mgr:
            # 1. Initialize browser & context (handles loading saved session)
            context = browser_mgr.create_context()
            page = context.new_page()
            
            # 2. Ensure authentication (validates session or performs fresh login)
            auth_mgr = AuthManager(browser_mgr)
            auth_mgr.ensure_authenticated(context, page)
            
            # Instantiate tasks
            nav_task = NavigateToReportTask(browser_mgr, context, page)
            wait_task = WaitForReportLoadTask(browser_mgr, context, page)
            metadata_task = GetReportMetadataTask(browser_mgr, context, page)
            
            # Process each URL sequentially
            for url in urls:
                logger.info(f"Processing URL: {url}")
                url_grids = []
                
                # Inline listener to capture JSON network grids
                def capture_grids(response):
                    if response.request.resource_type not in {"xhr", "fetch"}:
                        return
                    try:
                        content_type = response.headers.get("content-type", "")
                        if "application/json" in content_type or "text/json" in content_type:
                            body_text = response.text()
                            if body_text:
                                data = json.loads(body_text)
                                for grid in find_grids_in_json(data):
                                    parsed = parse_workday_grid(grid)
                                    if parsed.get("columns") and parsed.get("data"):
                                        url_grids.append(parsed)
                    except Exception:
                        pass
                
                # Register listener
                context.on("response", capture_grids)
                
                try:
                    nav_task.execute(url)
                    wait_task.execute()
                    metadata = metadata_task.execute()

                    # Pull the actual field/column NAMES out of the "Field"
                    # column of the Columns-tab grid rows (not the grid's
                    # header labels like "Business Object" / "Field" / etc).
                    field_rows = GetReportFieldsTask.execute_from_grids(url_grids)
                    fields = [row["field"] for row in field_rows]

                    results.append({
                        "url": url,
                        "status": "success",
                        "report_name": metadata.get("report_name") or "",
                        "report_type": metadata.get("report_type") or "",
                        "data_source": metadata.get("data_source") or "",
                        "source_filter": metadata.get("source_filter") or "",
                        "source_type": metadata.get("source_type") or "",
                        "primary_business_object": metadata.get("primary_business_object") or "",
                        "fields": fields,
                        "field_rows": field_rows,
                        "grids": url_grids
                    })
                except Exception as ex:
                    logger.error(f"Error processing URL {url}: {ex}")
                    results.append({
                        "url": url,
                        "status": "failed",
                        "message": str(ex)
                    })
                finally:
                    # Clean up listener to prevent bleed between URLs
                    try:
                        context.remove_listener("response", capture_grids)
                    except Exception:
                        pass
            
            return {
                "status": "success",
                "results": results
            }
            
    except Exception as e:
        logger.exception("An error occurred during the Workday automation workflow.")
        return {
            "status": "error",
            "message": f"Automation workflow failed: {str(e)}"
        }
