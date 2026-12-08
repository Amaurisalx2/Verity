import httpx
import pytest


@pytest.fixture(autouse=True)
def _no_real_network_for_cited_resources(monkeypatch):
    """The review never reaches a real repository from a test: every download client is refused unless a test passes its own."""
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network disabled in tests", request=request)

    monkeypatch.setattr("sei.ingest.fetch._client", lambda: httpx.Client(transport=httpx.MockTransport(refuse)))
