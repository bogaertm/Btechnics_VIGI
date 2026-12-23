"""Het uur in de replay-URL wordt gemeten aan de recorder zelf (clock.py)."""
import io
import re
import time
from datetime import datetime, timezone

import pytest
from PIL import Image

from custom_components.btechnics_vigi import clock as ck
from custom_components.btechnics_vigi.api import VigiClient, VigiError
from homeassistant.util import dt as dt_util
from tests.fake_rtsp import FakeRtsp
from tests.test_shares import U, call, coord, make, ready  # noqa: F401  fixture

WINTER = datetime(2026, 12, 23, 22, 0, tzinfo=timezone.utc).timestamp()
ZOMER = datetime(2026, 7, 14, 20, 0, tzinfo=timezone.utc).timestamp()


@pytest.fixture
async def maak(socket_enabled, monkeypatch):
    dt_util.set_default_time_zone(await dt_util.async_get_time_zone("Europe/Brussels"))
    srv = []

    async def _maak(offset, nu=WINTER, spans=None, index=None):
        t = {"nu": nu}
        monkeypatch.setattr(ck.time, "time", lambda: t["nu"])
        spans = spans or [(nu - 20000, nu - 5)]
        r = await FakeRtsp(offset, spans).start()
        srv.append(r)
        c = VigiClient(None, "127.0.0.1", "u", "p", rtsp_port=r.port)

        async def search(ch, day):
            return [{"start": s, "end": e, "parts": [[int(s), int(e)]]} for s, e in (index or spans)]
        c.record_search = search
        fout = []
        c.clock = ck.ReplayClock(c, lambda: [1], fout.append)
        return c, r, t, fout
    yield _maak
    for r in srv:
        r.srv.close()
    dt_util.set_default_time_zone(dt_util.UTC)


def gevraagd(c, ts, monkeypatch=None):
    m = re.search(r"starttime=(\w+)&", c.replay_url(1, ts, ts + 60))
    return datetime.strptime(m[1], "%Y%m%dt%H%M%Sz").replace(tzinfo=timezone.utc).timestamp()


@pytest.mark.parametrize("nu,offset,mode", [(WINTER, 3600, "lokaal"), (ZOMER, 7200, "lokaal"), (ZOMER, 3600, "standaard"),
                                            (WINTER, 0, "utc"), (ZOMER, 0, "utc")])
async def test_meet_hoe_de_recorder_het_uur_leest(maak, monkeypatch, nu, offset, mode):
    monkeypatch.setattr("custom_components.btechnics_vigi.api.oldest", lambda: 0)
    c, r, _, fout = await maak(offset, nu)
    with pytest.raises(VigiError):
        c.replay_url(1, nu - 3000, nu - 2000)          # zonder controle geen adres
    await c.ensure_clock()
    assert c.clock.mode == mode and fout == [None]
    assert gevraagd(c, nu - 3000) - offset == int(nu - 3000), "recorder zou een ander uur tonen"


@pytest.mark.parametrize("offset", [10800, 7200, -3600])
async def test_fout_uur_wordt_geweigerd(maak, offset):
    c, _, _, fout = await maak(offset)
    with pytest.raises(ck.ClockWrong):
        await c.ensure_clock()
    assert "klopt niet" in fout[-1]
    with pytest.raises(VigiError, match="klopt niet"):
        c.replay_url(1, time.time(), time.time() + 60)


async def test_recorder_loopt_voor(maak):
    c, *_ = await maak(3600, index=[(WINTER - 900, WINTER + 1800)])
    with pytest.raises(ck.ClockWrong):
        await c.ensure_clock()


async def test_bezet_is_geen_bewijs(maak):
    c, r, t, fout = await maak(3600)
    r.bezet = True
    with pytest.raises(VigiError, match="kon nog niet"):
        await c.ensure_clock()
    assert not fout                                      # geen vals alarm
    r.bezet = False
    await c.ensure_clock()
    n = len(r.asked)
    await c.ensure_clock()
    assert len(r.asked) == n                             # een uur geldig
    r.bezet, t["nu"] = True, WINTER + 4000
    await c.ensure_clock()                               # even bezet: vorige controle blijft
    assert c.clock.mode == "lokaal"
    t["nu"] = WINTER + 90000
    with pytest.raises(VigiError):
        await c.ensure_clock()


async def test_wissel_van_het_uur(maak):
    voor = datetime(2027, 3, 28, 0, 30, tzinfo=timezone.utc).timestamp()     # 01u30, om 02u00 begint het zomeruur
    c, r, t, _ = await maak(3600, voor)
    await c.ensure_clock()
    assert c.clock.mode == "lokaal" and not c.clock.unsure(voor - 900, voor)
    t["nu"] = na = voor + 7200
    r.spans.append((voor, na - 5))
    r.offset = 7200
    await c.ensure_clock()                               # meteen opnieuw gemeten, ook al was de vorige geen uur oud
    assert c.clock.mode == "lokaal" and c.clock.checked == na
    assert c.clock.unsure(voor - 900, voor) and not c.clock.unsure(na - 900, na)


async def test_camera_met_enkel_beweging(maak):
    c, *_ = await maak(3600, spans=[(WINTER - 9000, WINTER - 8960), (WINTER - 7000, WINTER - 6983)])
    await c.ensure_clock()
    assert c.clock.mode == "lokaal"


@pytest.fixture
def meting(monkeypatch):
    """Uitkomst van de meting voor een volledige integratie, zonder recorder."""
    uit = {"mode": "lokaal"}

    async def meet(self):
        if isinstance(uit["mode"], Exception):
            raise uit["mode"]
        return uit["mode"]
    monkeypatch.setattr(ck.ReplayClock, "_measure", meet)
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Brussels"))
    yield uit
    dt_util.set_default_time_zone(dt_util.UTC)


async def test_dossier_geweigerd_als_het_uur_fout_is(hass, meting, coord):
    meting["mode"] = ck.ClockWrong(ck.WRONG)
    coord.clock.mode = None
    from custom_components.btechnics_vigi.shares import ShareError
    with pytest.raises(ShareError, match="klopt niet"):
        await make(coord)
    assert not coord.shares.shares
    with pytest.raises(VigiError, match="klopt niet"):
        await coord.replay.start(1, int(time.time()) - 600, None, "m")
    with pytest.raises(VigiError, match="klopt niet"):
        now = int(time.time())
        await coord.clips.start(1, "Toog", now - 600, now - 500, [], "m")


async def test_oud_dossier_wordt_rechtgezet(hass, meting, coord, hass_client_no_auth):
    s, (key,) = await make(coord)
    await ready(coord, s["id"])
    m = coord.shares
    ts = m.frames[s["id"]][1][3]
    cl = await hass_client_no_auth()
    await call(cl, "open", key, {"code": key["code"]})
    await call(cl, "accept", key)
    await call(cl, "moment", key, {"channel": 1, "ts": ts})
    oud = m.folder / s["id"] / "1" / f"{ts}.jpg"
    oud.write_bytes(b"oude foto")
    await m._stop_prep(s["id"])
    for k in ("clock", "unsure"):                      # zoals een dossier van 0.9.2 bewaard is
        s.pop(k)
    await m._store.async_save(m._data())
    m._unsub()
    meting["mode"], coord.clock.mode = VigiError("bezet"), None
    m.frames.clear(), m.prep.clear()
    await m.async_load()
    s = m.shares[s["id"]]
    assert not oud.exists() and s["moments"][0]["ts"] == ts     # nog niet te meten: geen oude foto's meer tonen
    assert (await call(cl, "info", key))["channels"][0]["frames"] == []
    assert await m.photo(s, 1, ts, s["viewers"][0]) is None
    meting["mode"] = "lokaal"
    await m._tick()
    await ready(coord, s["id"])
    assert s["moments"][0]["ts"] == ts - coord.clock.shift(ts) and s["moments"][0]["fixed"]
    assert oud.read_bytes() != b"oude foto"
    n = s["moments"][0]["ts"]
    await m._tick()
    assert s["moments"][0]["ts"] == n                          # maar een keer
    await m.close(s["id"])


async def test_uur_van_de_opname_in_het_beeld(tmp_path):
    from custom_components.btechnics_vigi.shares import watermark
    p = tmp_path / "a.jpg"
    Image.new("RGB", (1280, 720), (90, 90, 90)).save(p)
    im = Image.open(io.BytesIO(watermark(p, "Sam, bekeken nu\nx", "Opname 21/12/2026 23:49:06"))).convert("L")
    hoek = im.crop((0, 700, 200, 720))
    assert hoek.getextrema()[0] < 25 and hoek.getextrema()[1] > 200
