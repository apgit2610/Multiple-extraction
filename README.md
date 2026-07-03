# Workday Custom Report Extractor

This folder contains a production-ready, modular web application that authenticates securely to Workday, caches your login session to prevent redundant logins, loads a specified custom report, and verifies its loaded state.

It provides a modern, dark-themed **glassmorphism Web UI** where you can paste report URLs, launch the background crawler, and view execution summaries.

---

## Project Structure

```text
Multiple_extraction/
│
├── core/
│   ├── __init__.py
│   ├── browser.py     # Playwright browser startup and cookie session cache manager
│   ├── auth.py        # Workday login automation & session validation
│   └── tasks.py       # Extensible task models (NavigateToReportTask, WaitForReportLoadTask)
│
├── static/
│   ├── index.html     # Glassmorphic user interface page
│   ├── style.css      # Dark-mode styling, ambient glow highlights, animations
│   └── app.js         # Frontend request handling, loading indicators, DOM updates
│
├── .env.example       # Environment variables template
├── .env               # Active server configurations and passwords (ignored by git)
├── requirements.txt   # Python dependency packages
├── app.py             # FastAPI entrypoint and orchestrator endpoint
└── README.md          # Technical documentation (this file)
```

---

## Technical Architecture

### 1. Browser Manager (`core/browser.py`)
* Wraps Playwright Chromium instance lifecycles.
* Implements a **cookie session storage mechanism** via Playwright's `storage_state`. When authenticated, it dumps browser context cookies to `session.json`. Subsequent runs reload `session.json` directly, bypassing the Workday login screens and reducing execution time from 20 seconds to 3-5 seconds.

### 2. Authentication Manager (`core/auth.py`)
* Reads credentials from environment variables (`.env`).
* Validates if the loaded cookie state is active by checking the main Workday page for the global search bar. If it fails, it inputs the username/password, logs in, waits for authentication validation, and stores the new session file.

### 3. Modular Task System (`core/tasks.py`)
Built on top of a base task interface (`BaseAutomationTask`), adding automation features is as simple as creating new subclasses.
* `NavigateToReportTask`: Navigates cleanly to the report URL.
* `WaitForReportLoadTask`: Smart waiter that checks for Workday networkidle state and watches loading indicators (spinners, overlays) to confirm the page has rendered completely before returning.

### 4. Web Application Layer (`app.py` & `static/`)
* **FastAPI Backend:** Configures structured logs, rotates log files (`app.log`), serves files, and provides the `/api/extract` POST endpoint.
* **Frontend Dashboard:** A responsive, animated interface using a dark mode theme with glassmorphic cards. Communicates asynchronously with the backend API and provides live visual updates.

---

## Installation & Setup

### 1. Install Dependencies
Run the package installations:
```bash
python -m pip install -r requirements.txt
```

### 2. Download Playwright Browsers
Install Chromium binaries required by Playwright:
```bash
python -m playwright install
```

### 3. Configure Credentials
Copy `.env.example` to `.env` and fill in your Workday credentials:
```bash
cp .env.example .env
```
Open `.env` and verify the values:
```env
WORKDAY_USERNAME=your_username
WORKDAY_PASSWORD=your_password
PLAYWRIGHT_HEADLESS=True
```

---

## Running the Application

Start the FastAPI local development server:
```bash
python -m uvicorn app:app --reload
```

* **Web UI URL:** Open [http://localhost:8000](http://localhost:8000) in your web browser.
* **API Swagger Documentation:** Open [http://localhost:8000/docs](http://localhost:8000/docs) to test the `/api/extract` endpoint using OpenAPI.

---

## How to Extend with New Tasks

The architecture is explicitly designed for easy modular upgrades. To add new automated behaviors:

1. **Implement your task in `core/tasks.py`:**
   ```python
   # Example: Downloading a generated report CSV or Excel
   class DownloadReportTask(BaseAutomationTask):
       def execute(self, download_dir: str):
           logger.info("Triggering report export/download...")
           # 1. Click download/export buttons on the page
           # 2. Wait for download event
           # 3. Save download file to target directory
           return {"download_status": "success", "file_path": "..."}
   ```
2. **Call it inside `app.py`:**
   ```python
   # Import your task
   from core.tasks import DownloadReportTask
   
   # Instantiate and run inside the extraction workflow:
   downloader = DownloadReportTask(browser_mgr, context, page)
   download_res = downloader.execute("/path/to/downloads")
   ```
