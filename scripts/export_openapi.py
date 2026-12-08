"""Write the API's OpenAPI schema to a file, so the frontend types come from the Pydantic models (plan 12.1)."""

import json
import sys
import tempfile
from pathlib import Path

from sei.api.app import create_app

out = Path(sys.argv[1] if len(sys.argv) > 1 else "openapi.json")
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    app = create_app(Path(tmp))
    schema = app.openapi()
    app.state.engine.dispose()
out.write_text(json.dumps(schema, indent=2), encoding="utf-8")
print(f"wrote {out}")
