import pytest
from aiohttp.test_utils import TestServer

from custom_components.btechnics_vigi import api
from tests.fake_nvr import FakeNVR

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
async def nvr(socket_enabled, monkeypatch):
    # de nagebootste recorder heeft opnames van 30/10/2026: de grens van 30 dagen telt vanaf die avond
    monkeypatch.setattr(api, "oldest", lambda: 1793394000 - api.MAX_AGE_S)
    f = FakeNVR()
    srv = TestServer(f.app())
    await srv.start_server()
    f.port = srv.port
    yield f
    await srv.close()
