import pytest


@pytest.fixture(autouse=True)
def isolated_desktop_lease(monkeypatch, tmp_path):
    """Unit tests never contend with a live mission's desktop lease."""
    monkeypatch.setenv("DESKTOP_MCP_LEASE_DIR", str(tmp_path / "lease"))
