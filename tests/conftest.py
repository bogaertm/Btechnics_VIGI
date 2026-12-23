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


@pytest.fixture(autouse=True)
def uur_gemeten(request, monkeypatch):
    """De controle van het uur heeft eigen tests (test_uur.py) met een nagebootste recorder; elders geldt ze als geslaagd."""
    if "test_uur" in request.node.nodeid:
        return
    from custom_components.btechnics_vigi.clock import ReplayClock

    async def meet(self):
        return "lokaal"
    monkeypatch.setattr(ReplayClock, "_measure", meet)
    monkeypatch.setattr(api.VigiClient, "clock", UtcKlok())


class UtcKlok:
    """Voor tests met een losse client: geen omzetting."""
    @staticmethod
    def shift(ts):
        return 0

    async def ensure(self):
        pass
