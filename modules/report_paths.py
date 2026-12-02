from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REPORTS_DIR = BASE_DIR / "reports"

def get_report_dir(module_name):
    path = REPORTS_DIR / module_name
    path.mkdir(parents=True, exist_ok=True)
    return path
