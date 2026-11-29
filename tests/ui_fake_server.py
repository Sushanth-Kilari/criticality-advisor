"""TEST DOUBLE for eyeballing the UI without a Gemini key. NOT part of the product.

Serves the real app with a canned gateway, so layout and interactions can be checked. Every
answer it returns is a fixed placeholder, which is exactly why the shipped app never uses it.
Run:  python -m uvicorn tests.ui_fake_server:app --port 8765
"""

from app.config import Settings
from app.main import create_app
from tests.test_service import FakeGateway

app = create_app(
    Settings(
        _env_file=None,
        GEMINI_API_KEY="placeholder-key-for-ui-test",
        GEMINI_MODEL="ui-test-double",
        cache_ttl_seconds=0,
        rate_limit_per_minute=600,
    ),
    FakeGateway(),
)
