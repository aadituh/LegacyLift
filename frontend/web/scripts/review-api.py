"""Serve a persistent, local-only review workspace without touching the project database."""
import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root / "backend" / "src"))
# The review instance always uses its own JSON store, including at import time.
os.environ["DATABASE_URL"] = ""
os.environ["LEGACYLIFT_DATABASE_URL"] = ""

import uvicorn
from legacylift.config import Settings
from legacylift.main import create_app

directory = root / "backend" / "data" / "web-review"
directory.mkdir(parents=True, exist_ok=True)
settings = Settings(_env_file=[root / ".env", root / "backend" / ".env"]).model_copy(
    update={
        "database_url": None,
        "data_dir": directory,
        "require_login": False,
        "enable_runner": False,
        "neon_auth_url": "",
    }
)
app = create_app(settings)
service = app.state.project_service
# Without sign-in the site lists only projects that have no owner.
if all(project.owner_id is not None for project in service.list_projects()):
    service.analyze(service.create_demo_project())
print("Review API: http://127.0.0.1:8000; data: backend/data/web-review", flush=True)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)

