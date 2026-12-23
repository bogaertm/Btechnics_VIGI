"""Hoogstens 30 dagen terug (vraag Matthias 23/12/2026): elke weg naar beelden weigert wat ouder is."""
import time
from datetime import datetime, timedelta

import aiohttp
import pytest
from homeassistant.util import dt as dt_util

from custom_components.btechnics_vigi import api
from custom_components.btechnics_vigi import shares as sh
from custom_components.btechnics_vigi.api import VigiClient, VigiError
from custom_components.btechnics_vigi.clips import ClipManager
from custom_components.btechnics_vigi.replay import ReplayManager
from tests.conftest import UtcKlok
from tests.test_api import client
from tests.test_shares import coord, klok, make  # noqa: F401  fixtures

DAG = 86400


def test_grens_is_30_dagen():
    assert api.MAX_AGE_S == 30 * DAG
    c, now = VigiClient(None, "1.2.3.4", "u", "p"), time.time()
    assert "/replay/1/" in c.replay_url(1, now - 30 * DAG + 60, now - 30 * DAG + 120)
    for oud in (30 * DAG + 60, 31 * DAG, 37 * DAG):
        with pytest.raises(VigiError, match="30 dagen"):
            c.replay_url(1, now - oud, now - oud + 60)


async def test_kalender_en_zoeken(nvr, monkeypatch):
    monkeypatch.undo()   # echte klok
    now = time.time()

    def day(n):
        return (datetime.now(dt_util.get_default_time_zone()) - timedelta(days=n)).strftime("%Y%m%d")

    # een stuk dat over de grens loopt, een te oud stuk en een recent stuk
    nvr.segments = [(int(now - 32 * DAG), int(now - 31 * DAG)), (int(now - 30 * DAG - 3600), int(now - 30 * DAG + 7200)),
                    (int(now - DAG), int(now - DAG + 60))]
    async with aiohttp.ClientSession() as s:
        c = client(s, nvr)
        c.clock = UtcKlok()
        segs = await c.record_search(1, day(1))
        assert len(segs) == 2 and segs[0]["start"] >= now - 30 * DAG
        assert "/replay/" in c.replay_url(1, segs[0]["start"], segs[0]["end"])   # het oudste stuk opent echt
        calls = len(nvr.calls)
        assert await c.record_search(1, day(32)) == [] and len(nvr.calls) == calls

        async def request(*a, **k):
            return {"days": [{"day": day(n)} for n in (37, 32, 29, 0)]}
        c.request = request
        assert await c.record_days(1, "202611", "202612") == [day(29), day(0)]


async def test_afspelen_en_downloaden(hass, tmp_path):
    c, oud = VigiClient(None, "1.2.3.4", "u", "p"), int(time.time()) - 31 * DAG
    with pytest.raises(VigiError, match="30 dagen"):
        await ReplayManager(hass, c).start(1, oud, oud + 60, "x")
    m = ClipManager(hass, c, tmp_path / "c")
    with pytest.raises(ValueError, match="30 dagen"):
        await m.start(1, "Opslag", oud, oud + 60, [], "x")
    # recente vensters met oude deelstukken mogen geen achterpoort zijn
    now = int(time.time())
    with pytest.raises(ValueError):
        await m.start(1, "Opslag", now - 100, now - 60, [[oud, oud + 60]], "x")
    assert not m.clips


async def test_dossier_vervalt_met_de_beelden(coord, klok):  # noqa: F811
    now = int(time.time())
    with pytest.raises(sh.ShareError, match="30 dagen"):
        await make(coord, start=now - 30 * DAG - 60, end=now - 30 * DAG + 600)
    with pytest.raises(sh.ShareError, match="binnen het uur"):
        await make(coord, start=now - 30 * DAG + 1800, end=now - 30 * DAG + 2400)
    s, (key,) = await make(coord, start=now - 29 * DAG, end=now - 29 * DAG + 120)   # vraagt 3 dagen
    assert s["expires"] == s["start"] + 30 * DAG
    klok.extra = DAG + 5
    assert coord.shares.find(key["token"]) is None
    await coord.shares._tick()
    assert s["state"] == "verlopen" and not (coord.shares.folder / s["id"]).exists()
