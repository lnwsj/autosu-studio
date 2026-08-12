"""Regression test fixtures — re-use root + L2 fixtures."""
# Re-export from root conftest
from tests.api.conftest import auth_token, auth_headers  # noqa: F401
