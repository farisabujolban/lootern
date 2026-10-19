"""Production ASGI entry point. Reusable construction lives in factory.py."""

import os

from .factory import create_app as create_app

app = create_app(require_web_assets=os.environ.get("LOOTERN_REQUIRE_WEB_BUILD") == "1")
