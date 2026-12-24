"""Dossiers (shares.py): foto's, persoonlijke link met code, rechten, voorrang en opruimen."""
import asyncio
import io
import json
import os
import sys
import time
from pathlib import Path

import pytest
from PIL import Image, ImageChops
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.btechnics_vigi import ophalen as op
from custom_components.btechnics_vigi import shares as sh
from custom_components.btechnics_vigi.api import VigiClient, VigiError
from custom_components.btechnics_vigi.clips import ClipManager
from custom_components.btechnics_vigi.const import DOMAIN
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.setup import async_setup_component

FAKE = str(Path(__file__).parent / "fake_ffmpeg.py")
K = "/api/btechnics_vigi/kijk"


@pytest.fixture
async def coord(hass, tmp_path, monkeypatch):
    # ffmpeg met de python van de tests (PIL nodig)
    run = tmp_path / "ffmpeg"
    run.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
    os.chmod(run, 0o755)
    monkeypatch.setattr(ClipManager, "_binary", lambda self: str(run))
    monkeypatch.setattr(hass.config, "config_dir", str(tmp_path / "config"))
    for m in (op, sh):                 # de schijf van de testmachine telt niet mee
        monkeypatch.setattr(m, "MIN_FREE", 0)

    async def devices(self):
        return [{"channel": 1, "name": "Toog", "alias": None, "online": True, "ip": "x", "mac": "y"},
                {"channel": 2, "name": "Ingang", "alias": None, "online": True, "ip": "x", "mac": "y"}]

    async def search(self, channel, day, *a):
        now = int(time.time())
        return [{"start": now - 7200, "end": now, "parts": [[now - 7200, now - 1800], [now - 1500, now]]}]
    async def request(self, *a, **k):
        raise VigiError("geen recorder in deze test")
    monkeypatch.setattr(VigiClient, "request", request)
    monkeypatch.setattr(VigiClient, "devices", devices)
    monkeypatch.setattr(VigiClient, "record_search", search)
    assert await async_setup_component(hass, "http", {})
    e = MockConfigEntry(domain=DOMAIN, data={CONF_HOST: "1.2.3.4", CONF_USERNAME: "u", CONF_PASSWORD: "p"}, options={"events": False})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    yield hass.data[DOMAIN][e.entry_id]
    if hass.data[DOMAIN].get(e.entry_id):
        await hass.config_entries.async_unload(e.entry_id)


class Klok:
    """Klok van shares.py vooruitzetten zonder asyncio stil te leggen."""
    extra = 0
    monotonic = staticmethod(time.monotonic)

    def time(self):
        return time.time() + self.extra


@pytest.fixture
def klok(monkeypatch):
    k = Klok()
    monkeypatch.setattr(sh, "time", k)
    return k


class U:
    name, id = "Matthias", "m"


async def make(c, viewers=("Sam",), dur=600, ago=3600, **kw):
    now = int(time.time())
    d = {"title": "Diefstal toog", "reason": "kassa weg", "channels": [1], "start": now - ago, "end": now - ago + dur, "hint": None, "hours": 72}
    return await c.shares.create(U, **{**d, **kw}, viewers=list(viewers))


async def ready(c, sid, state="klaar", sec=15):
    t = time.monotonic()
    while c.shares.progress(sid)["state"] == "bezig" and time.monotonic() - t < sec:
        await asyncio.sleep(0.05)
    assert c.shares.progress(sid)["state"] == state, c.shares.progress(sid)


async def call(cl, act, key, data=None, code=200):
    r = await cl.post(f"{K}/{act}", json=data or {}, headers={"X-Kijk": key["token"]})
    assert r.status == code, (act, r.status, await r.text())
    return await r.read() if act == "foto" and code == 200 else await r.json()


async def test_volledige_weg_van_een_kijker(hass, coord, hass_client_no_auth):
    s, (key,) = await make(coord, start=int(time.time()) - 2100, end=int(time.time()) - 1200)   # met een gat van 5 min
    await ready(coord, s["id"])
    fr = coord.shares.frames[s["id"]][1]
    now = int(time.time())
    assert fr == sorted(set(fr)) and not [t for t in fr if now - 1790 < t < now - 1510], "foto in het gat"
    cl = await hass_client_no_auth()
    r = await cl.get(K)
    html = await r.text()
    assert r.status == 200 and "__NONCE__" not in html and "Diefstal" not in html and "script-src 'nonce-" in r.headers["Content-Security-Policy"]
    assert (await call(cl, "info", key, code=403))["code"]
    await call(cl, "open", key, {"code": "abc"}, 403)
    d = await call(cl, "open", key, {"code": f"{key['code'][:3]} {key['code'][3:]}"})
    assert not d["accepted"] and "channels" not in d
    await call(cl, "foto", key, {"channel": 1, "ts": fr[0]}, 403)                 # eerst de afspraken bevestigen
    d = await call(cl, "accept", key)
    assert [t + d["start"] for t in d["channels"][0]["frames"]] == fr
    img = await call(cl, "foto", key, {"channel": 1, "ts": fr[0]})
    raw = await coord.shares.photo(s, 1, fr[0], None)
    diff = ImageChops.difference(Image.open(io.BytesIO(img)), Image.open(io.BytesIO(raw)))
    assert max(x[1] for x in diff.getextrema()) > 40, "geen naam in het beeld"
    d = await call(cl, "moment", key, {"channel": 1, "ts": fr[2], "x": .5, "y": 7, "note": "<b>rode trui</b>"})
    assert d["moments"][0]["y"] == 1 and "<" not in d["moments"][0]["note"]
    await call(cl, "moment", key, {"channel": 2, "ts": fr[2]}, 403)               # camera niet in het dossier
    await call(cl, "moment", key, {"channel": 1, "ts": s["end"] + 9}, 403)
    await call(cl, "moment", key, {"channel": 1, "ts": fr[2], "x": "nan", "y": "inf"})
    json.dumps(coord.shares.admin_view(s), allow_nan=False)
    a = coord.shares.admin_view(s)["viewers"][0]
    assert a["seen"]["1"]["n"] == 1 and not {"token", "code", "salt", "session"} & set(a)
    r = await cl.post(f"{K}/foto", data="[1]", headers={"X-Kijk": key["token"]})
    assert r.status == 403


async def test_link_vast_aan_een_toestel_en_eigen_gegevens(coord, hass_client_no_auth):
    s, (k1, k2) = await make(coord, ("Sam", "Noor"))
    a, b = await hass_client_no_auth(), await hass_client_no_auth()
    await call(a, "open", k1, {"code": k1["code"]})
    assert "ander toestel" in (await call(b, "open", k1, {"code": k1["code"]}, 403))["error"]
    await call(b, "open", k2, {"code": k2["code"]})
    await call(a, "info", k2, code=403)                                            # cookie van Sam werkt niet voor Noor
    await call(a, "accept", k1), await call(b, "accept", k2)
    d = await call(a, "moment", k1, {"channel": 1, "ts": s["start"] + 5, "note": "x"})
    assert (await call(b, "info", k2))["moments"] == []
    await call(b, "wis", k2, {"id": d["moments"][0]["id"]})
    assert len(s["moments"]) == 1                                                  # andermans aanduiding blijft
    nieuw = await coord.shares.renew(s["id"], k1["viewer"])
    assert (await call(a, "info", k1, code=403))["gone"]
    await call(b, "open", nieuw, {"code": nieuw["code"]})
    await coord.shares.revoke(s["id"], k1["viewer"])
    assert (await call(b, "info", nieuw, code=403))["gone"]


async def test_codes_raden(coord, hass_client_no_auth, klok):
    s, (key,) = await make(coord)
    cl = await hass_client_no_auth()
    fout = "000000" if key["code"] != "000000" else "111111"
    # gelijktijdig proberen mag de grens niet omzeilen
    await asyncio.gather(*[cl.post(f"{K}/open", json={"code": fout}, headers={"X-Kijk": key["token"]}) for _ in range(12)])
    assert s["viewers"][0]["fails_total"] == 5
    assert "Te veel" in (await call(cl, "open", key, {"code": key["code"]}, 403))["error"]
    klok.extra += (sh.LOCK_S + 1)
    await call(cl, "open", key, {"code": key["code"]})


async def test_onbekende_links_afgeremd_zonder_ip_ban(hass, coord, hass_client_no_auth):
    cl = await hass_client_no_auth()
    for _ in range(25):
        r = await cl.post(f"{K}/info", json={}, headers={"X-Kijk": "raden"})
        assert r.status == 403
    assert "geduld" in (await r.json())["error"]


async def test_stoppen_en_vervallen_wissen_de_fotos(coord, hass_client_no_auth, klok):
    s, (key,) = await make(coord)
    await ready(coord, s["id"])
    d = coord.shares.folder / s["id"]
    assert list(d.rglob("*.jpg"))
    klok.extra += (72 * 3600 + 1)
    assert coord.shares.find(key["token"]) is None                                 # ook voor de minuutcontrole al dicht
    await coord.shares._tick()
    assert not d.exists() and s["state"] == "verlopen" and s["id"] in coord.shares.shares
    klok.extra += (sh.KEEP_CLOSED_S + 1)
    await coord.shares._tick()
    assert not coord.shares.shares
    klok.extra = 0
    s, _ = await make(coord, dur=1200)
    await coord.shares.close(s["id"])                                              # tijdens het klaarzetten
    assert not (coord.shares.folder / s["id"]).exists() and not coord.shares._delen and not coord.clips._slots._busy


async def test_grenzen(coord):
    now = int(time.time())
    for kw in ({"start": now - 40 * 86400, "end": now - 40 * 86400 + 600}, {"dur": 13 * 3600, "ago": 14 * 3600}, {"channels": [9]},
               {"reason": "x"}, {"viewers": [" "]}, {"dur": 10}, {"channels": [1, 2], "dur": 43000, "ago": 50000, "title": ""}):
        with pytest.raises(sh.ShareError):
            await make(coord, **kw)
    assert not coord.shares.shares


async def test_bekijken_krijgt_voorrang(coord, monkeypatch):
    monkeypatch.setenv("FAKE_SLOW", "1.5")
    s, _ = await make(coord, dur=1200)
    t = time.monotonic()
    def lopend():
        return [d for d in coord.shares._delen[s["id"]] if d.b > d.a and d.proc]
    while len(lopend()) < 3 and time.monotonic() - t < 8:
        await asyncio.sleep(0.02)
    assert len(lopend()) == 3
    t = time.monotonic()
    clip = await coord.clips.start(1, "Toog", int(time.time()) - 900, int(time.time()) - 890, [], "Matthias")
    while clip.state != "ready" and time.monotonic() - t < 5:
        await asyncio.sleep(0.02)
    assert clip.state == "ready" and time.monotonic() - t < 1.2, "bekijken moest wachten op het dossier"
    monkeypatch.setenv("FAKE_SLOW", "0")
    await ready(coord, s["id"])
    p = coord.shares.progress(s["id"])
    assert p["done"] == p["total"] and not p["failed"]                             # het gestopte deel kwam terug
    assert coord.clips._slots._busy == 0


async def stil(c, monkeypatch, **kw):
    """Dossier met enkel de lijst van de recorder: niets wordt opgehaald tenzij een kijker het vraagt."""
    async def niets(*a):
        await asyncio.sleep(3600)
    monkeypatch.setattr(c.shares, "_worker", niets)
    s, keys = await make(c, **{"dur": 1200, **kw})
    t = time.monotonic()
    while not c.shares.parts.get(s["id"]) and time.monotonic() - t < 5:
        await asyncio.sleep(0.01)
    return s, keys


async def binnen(cl, key, wacht_mee=True):
    d = await call(cl, "open", key, {"code": key["code"]})
    return await call(cl, "accept", key) if wacht_mee else d


async def beeld(cl, key, ch, ms, n=1, code=200):
    """Zoals de kijkpagina: vragen, ontcijferen en in stukken delen."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    r = await cl.post(f"{K}/beeld", json={"channel": ch, "ms": ms, "n": n}, headers={"X-Kijk": key["token"]})
    assert r.status == code, await r.text()
    assert "no-store" in r.headers["Cache-Control"]
    if "X-Stukken" not in r.headers:
        return await r.json()
    raw = await r.read()
    assert b"ftyp" not in raw and b"rtsp" not in raw, "niet versleuteld"
    info = await call(cl, "info", key)
    dec = Cipher(algorithms.AES(bytes.fromhex(info["sleutel"])), modes.CTR(raw[:16])).decryptor()
    klaar, uit = dec.update(raw[16:]) + dec.finalize(), []
    for x in r.headers["X-Stukken"].split(","):
        a, d, lengte = map(int, x.split(":"))
        uit.append((a, d, klaar[:lengte]))
        klaar = klaar[lengte:]
    assert not klaar
    return uit


async def test_hint_eerst(coord, monkeypatch):
    s, _ = await stil(coord, monkeypatch)
    m, sid, a = coord.shares, s["id"], s["start"]
    assert m._kies(s).a == a
    s["hint"] = a + 700
    d = m._kies(s)
    assert (d.a, d.b) == (a + 670, a + 790)                                        # vanaf een halve minuut ervoor
    m._plek[sid]["v"] = (1, a + 300, time.monotonic())                             # wie nu kijkt gaat voor
    assert m._kies(s).a == a + 300
    m.video[sid][1] = [((a + 300) * 1000, 60_000)]
    assert m._kies(s).a == a + 360                                                 # en dan wat daarop volgt


async def test_herstart_houdt_dossier_en_fotos(hass, coord, hass_client_no_auth):
    s, (key,) = await make(coord)
    await ready(coord, s["id"])
    n = coord.shares.progress(s["id"])["photos"]
    entry = coord.entry
    cl = await hass_client_no_auth()
    await call(cl, "open", key, {"code": key["code"]})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    c2 = hass.data[DOMAIN][entry.entry_id]
    assert c2 is not coord
    await ready(c2, s["id"])
    await asyncio.sleep(0)
    assert c2.shares.progress(s["id"])["photos"] == n
    await call(cl, "info", key)                                                    # de kijker blijft aangemeld


async def test_link_tijdens_het_opstarten(coord, hass_client_no_auth):
    """Tijdens een herstart mag een goede link niet als vervallen gelden (gevonden 24/12/2026)."""
    s, (key,) = await make(coord)
    cl, m = await hass_client_no_auth(), coord.shares
    bewaard, m.shares, m._loaded = m.shares, {}, False
    for _ in range(25):
        await call(cl, "info", key, code=503)
    m.shares, m._loaded = bewaard, True
    assert (await call(cl, "info", key, code=403))["code"]                         # gewoon verder, niet afgeremd


async def test_afgebroken_stroom_geeft_geen_stil_gat(coord, monkeypatch, tmp_path):
    cut = tmp_path / "kort"
    monkeypatch.setenv("FAKE_CUT_FILE", str(cut))
    echt = asyncio.sleep
    monkeypatch.setattr(op.asyncio, "sleep", lambda s: echt(min(s, .05)))
    cut.write_text("1")                                    # een keer afgebroken: opnieuw ophalen vult het gat
    s, _ = await make(coord, dur=120)
    await ready(coord, s["id"])
    fr = coord.shares.frames[s["id"]][1]
    assert max(b - a for a, b in zip(fr, fr[1:])) <= 3 and s["end"] - fr[-1] <= 3
    assert coord.shares.progress(s["id"])["failed"] == 0
    cut.write_text("altijd")                               # blijft afbreken: wat er is tonen, en het melden
    s, _ = await make(coord, dur=120)
    await ready(coord, s["id"])
    p = coord.shares.progress(s["id"])
    assert p["failed"] == 60 and "konden niet opgehaald worden" in p["error"] and p["photos"]
    assert not list((coord.shares.folder / s["id"]).rglob("*.tmp*"))


async def test_recorder_weg(coord, monkeypatch):
    async def stuk(self, *a):
        raise VigiError("weg")
    real = asyncio.sleep
    monkeypatch.setattr(VigiClient, "record_search", stuk)
    monkeypatch.setattr(op.asyncio, "sleep", lambda s: real(0))
    s, _ = await make(coord)
    t = time.monotonic()
    while coord.shares.progress(s["id"])["state"] == "bezig" and time.monotonic() - t < 5:
        await real(0.01)
    assert coord.shares.progress(s["id"])["state"] == "fout"


async def test_ws_enkel_voor_beheerders(hass, coord, hass_ws_client, hass_client, hass_admin_user):
    ws = await hass_ws_client(hass)
    now = int(time.time())
    msg = {"type": f"{DOMAIN}/share/create", "title": "T", "reason": "reden", "channels": [1], "start": now - 3600, "end": now - 3400, "viewers": ["Sam"]}
    await ws.send_json({"id": 1, **msg})
    r = await ws.receive_json()
    assert r["success"] and len(r["result"]["keys"][0]["code"]) == 6
    sid = r["result"]["share"]["id"]
    await ready(coord, sid)
    http = await hass_client()
    ts = coord.shares.frames[sid][1][3]
    assert (await http.get(f"/api/btechnics_vigi/dossier/{sid}/1/{ts + 2}")).status == 200
    hass_admin_user.groups = []
    for i, m in enumerate((msg, {"type": f"{DOMAIN}/share/list"}, {"type": f"{DOMAIN}/share/action", "share_id": sid, "action": "delete"}), 2):
        await ws.send_json({"id": i, **m})
        r = await ws.receive_json()
        assert not r["success"] and r["error"]["code"] == "unauthorized"
    assert (await http.get(f"/api/btechnics_vigi/dossier/{sid}/1/{ts}")).status == 403
    assert sid in coord.shares.shares


async def test_eigen_cameranamen_overal(hass, coord, hass_ws_client, hass_client_no_auth, hass_admin_user):
    s, (key,) = await make(coord, channels=[1, 2])
    ws = await hass_ws_client(hass)

    async def zet(i, names):
        await ws.send_json({"id": i, "type": f"{DOMAIN}/names/set", "names": names})
        return await ws.receive_json()
    r = await zet(1, {"1": "  Café   toog <b>", "2": "Ingang"})
    assert [(c["channel"], c["name"], c["model"]) for c in r["result"]["channels"]] == [(1, "Café toog b", "Toog"), (2, "Ingang", "Ingang")]
    assert not (await zet(2, {"1": "ingang"}))["success"]                         # dubbele naam
    assert not (await zet(3, {"9": "x"}))["success"]
    cl = await hass_client_no_auth()                                              # bestaand dossier, beheerder en kijker
    await call(cl, "open", key, {"code": key["code"]})
    d = await call(cl, "accept", key)
    assert [c["name"] for c in d["channels"]] == ["Café toog b", "Ingang"] == [c["name"] for c in coord.shares.admin_view(s)["channels"]]
    await hass.async_block_till_done()
    assert any("Café toog b" in x.name for x in hass.states.async_all("binary_sensor"))
    await coord.async_refresh()                                                   # de recorder overschrijft de naam niet
    assert coord.channel(1)["name"] == "Café toog b"
    eid = coord.entry.entry_id                                                    # ook na een herstart
    await hass.config_entries.async_reload(eid)
    await hass.async_block_till_done()
    c2 = hass.data[DOMAIN][eid]
    assert c2.channel(1)["name"] == "Café toog b"
    assert (await zet(4, {"1": ""}))["result"]["channels"][0]["name"] == "Toog"
    hass_admin_user.groups = []
    assert (await zet(5, {"1": "x"}))["error"]["code"] == "unauthorized"


@pytest.fixture
def wa(hass):
    uit = []

    async def stuur(call):
        if uit and uit[0] == "stuk":
            raise RuntimeError("geheim nummer in de fout")
        uit.append((call.data["target"], call.data["message"]))
    hass.services.async_register("whatsapp", "send_message", stuur)
    hass.config.external_url = "https://ha.example"
    return uit


def test_gsm_nummers():
    from custom_components.btechnics_vigi.messages import MessageError, phone_number
    for t in ("0470 12 34 56", "0470/12.34.56", "+32 470 12 34 56", "+32 (0)470 12 34 56", "0032470123456", "32470123456"):
        assert phone_number(t) == "32470123456", t
    assert phone_number("+31 6 12345678") == "31612345678"
    for t in ("", "abc", "0470 12 34", "09 123 45 67", "0470123456 of 0471123456", "32470123456, 32470123457", "+12"):
        with pytest.raises(MessageError):
            phone_number(t)


async def test_whatsapp_link_en_code(hass, coord, wa, hass_ws_client, hass_client_no_auth, klok, caplog):
    ws, n = await hass_ws_client(hass), iter(range(1, 99))

    async def cmd(soort, **k):
        await ws.send_json({"id": next(n), "type": f"{DOMAIN}/{soort}", **k})
        r = await ws.receive_json()
        return r["result"] if r["success"] else r["error"]["message"]
    r = await cmd("contacts", action="set", name="Kijker Een", phone="0470 12 34 56")
    assert "al in de lijst" in await cmd("contacts", action="set", name="Ander", phone="+32470123456")
    cid = r["contacts"][0]["id"]
    now = int(time.time())
    r = await cmd("share/create", title="T", reason="reden", channels=[1], start=now - 3600, end=now - 3400, viewers=["Zonder nummer"], contacts=[cid])
    s = r["share"]
    een, geen = s["viewers"]
    assert een["wa"] and not geen["wa"] and "phone" not in een and not wa          # maken verstuurt niets
    assert "geen gsm-nummer" in await cmd("share/action", share_id=s["id"], action="send", viewer=geen["id"])
    r = await cmd("share/action", share_id=s["id"], action="send", viewer=een["id"], intro="Kan je <b>kijken</b>?")
    assert not r["keys"] and r["share"]["viewers"][0]["sent"]
    doel, txt = wa[0]
    link = next(x for x in txt.split() if "/kijk#" in x)
    assert doel == "32470123456" and link.startswith("https://ha.example/api/btechnics_vigi/kijk#") and "<" not in txt and "\"T\"" not in txt
    key = {"token": link.split("#")[1]}
    cl = await hass_client_no_auth()
    assert (await call(cl, "info", key, code=403))["wa"]
    assert "Vraag eerst" in (await call(cl, "open", key, {"code": "123456"}, 403))["error"]
    res = await asyncio.gather(*(cl.post(f"{K}/code", json={}, headers={"X-Kijk": key["token"]}) for _ in range(4)))
    assert sorted(x.status for x in res) == [200, 403, 403, 403] and len(wa) == 2  # vier tikken, een bericht
    code1 = wa[1][1].split()[3].strip(".")
    klok.extra = 11 * 60
    assert "vervallen" in (await call(cl, "open", key, {"code": code1}, 403))["error"]
    await call(cl, "code", key)
    code2 = wa[2][1].split()[3].strip(".")
    d = await call(cl, "open", key, {"code": code2})
    assert d["name"] == "Kijker Een"
    ander = await hass_client_no_auth()
    klok.extra += 120
    await call(ander, "code", key, code=403)                                       # al in gebruik: geen code meer
    assert len(wa) == 3
    store = coord.shares.shares[s["id"]]
    assert code2 not in json.dumps(store) and key["token"] not in json.dumps(store)
    wa.insert(0, "stuk")
    r = await cmd("share/action", share_id=s["id"], action="send", viewer=een["id"])
    assert "kon het bericht niet versturen" in r 
    eigen = " ".join(x.getMessage() for x in caplog.records if "btechnics_vigi" in x.name)
    assert "WhatsApp versturen mislukt" in eigen and "geheim" not in eigen and "32470123456" not in eigen
    await cmd("share/action", share_id=s["id"], action="close")
    assert "32470123456" not in json.dumps(store)
    hass.services.async_remove("whatsapp", "send_message")
    assert not (await cmd("share/list"))["wa"]


async def test_register_van_raadplegingen(hass, coord, hass_ws_client, hass_client, hass_client_no_auth, hass_admin_user, klok):
    ws = await hass_ws_client(hass)
    m = coord.shares
    s, (key,) = await make(coord)
    sid = s["id"]
    await ready(coord, sid)
    http, ts = await hass_client(), m.frames[sid][1][0]
    url = f"/api/btechnics_vigi/dossier/{sid}/1/"
    for _ in range(3):
        assert (await http.get(url + str(ts))).status == 200
    assert (await http.get(url + "5")).status == 404            # geen beeld gezien, dus geen regel
    klok.extra = sh.VIEW_GAP_S + 5
    assert (await http.get(url + str(ts))).status == 200
    await call(await hass_client_no_auth(), "open", key, {"code": key["code"]})

    async def vraag(i, **msg):
        await ws.send_json({"id": i, **msg})
        return await ws.receive_json()
    act = {"type": f"{DOMAIN}/share/action", "share_id": sid}
    for i, extra in enumerate(({"action": "add", "name": "Lou"}, {"action": "renew", "viewer": key["viewer"]},
                               {"action": "revoke", "viewer": key["viewer"]}, {"action": "delete"}), 1):
        assert (await vraag(i, **act, **extra))["success"]
    assert sid not in m.shares
    rows = (await vraag(9, type=f"{DOMAIN}/share/register", share_id=sid))["result"]["register"]
    ik = hass_admin_user.name
    assert [(r["who"], r["what"], r.get("n")) for r in reversed(rows)] == [
        ("Matthias", "dossier gemaakt", None), (ik, "foto's bekeken als beheerder", 3), (ik, "foto's bekeken als beheerder", 1),
        ("Sam", "dossier geopend als kijker", None), (ik, "kijker Lou toegevoegd", None), (ik, "nieuwe link voor Sam", None),
        (ik, "toegang gestopt voor Sam", None), (ik, "dossier gestopt, foto's gewist", None), (ik, "verslag verwijderd", None)]
    # een andere manager leest hetzelfde register terug: het overleeft een herstart
    await m.stop_all()
    nieuw = sh.ShareManager(hass, coord, m.folder)
    await nieuw.async_load()
    assert nieuw.register == m.register
    klok.extra = sh.REGISTER_S + 3600
    await nieuw._tick()
    assert nieuw.register == []
    await nieuw.stop_all()
    hass_admin_user.groups = []
    assert (await vraag(10, type=f"{DOMAIN}/share/register"))["error"]["code"] == "unauthorized"


async def test_opname_bekeken_komt_in_register(hass, coord, hass_admin_user):
    from types import SimpleNamespace

    from custom_components.btechnics_vigi.views import _log_download
    clip = SimpleNamespace(id="c1", start=time.time() - 900, end=time.time() - 600, channel_name="Toog")
    coord.clips.clips["c1"] = clip
    _log_download(hass, hass_admin_user, clip, "bekeken")
    coord.clips.clips.pop("c1")
    r = coord.shares.register[-1]
    assert r["who"] == hass_admin_user.name and r["what"].startswith("opname bekeken: Toog") and r["share"] is None


async def test_schijf_loopt_niet_vol(hass, coord, hass_admin_user, monkeypatch):
    m, now, gb = coord.shares, int(time.time()), 10**9
    k = dict(title="T", reason="reden", channels=[1], start=now - 3700, end=now - 100, hint=None, hours=24, viewers=["Een"])
    for x in (op, sh):
        monkeypatch.setattr(x, "MIN_FREE", 10 * gb)
    for free, used, fout in ((10.05 * gb, 0, "schijfruimte"), (40 * gb, 11.95 * gb, "Alle dossiers samen")):
        monkeypatch.setattr(m, "usage", lambda f=free, u=used: (f, u))
        with pytest.raises(sh.ShareError, match=fout):
            await m.create(hass_admin_user, **k)
        assert not m.shares and m._size_left() < 0.1 * gb
    # ook wat nog klaargezet wordt telt mee
    monkeypatch.setattr(m, "usage", lambda: (40 * gb, 10 * gb))
    m.prep["ander"] = {"state": "bezig", "total": 3600, "failed": 0}
    with pytest.raises(sh.ShareError, match="Alle dossiers samen"):
        await m.create(hass_admin_user, **k)
    m.prep.clear()
    monkeypatch.undo()
    # echt gemeten: bytes in de map, en niets meer na het stoppen
    (m.folder / "x" / "1").mkdir(parents=True)
    (m.folder / "x" / "1" / "5.jpg").write_bytes(b"0" * 1234)
    assert m.usage()[1] == 1234


async def test_foto_s_op_schijf_buiten_de_back_up(hass, coord, hass_admin_user):
    """/tmp is werkgeheugen bij HA OS: de foto's horen op de schijf, maar niet in de back-up."""
    from pathlib import PurePath

    from homeassistant.components.backup.const import EXCLUDE_FROM_BACKUP
    rel = coord.shares.folder.relative_to(hass.config.config_dir)
    assert any(PurePath(*rel.parts[:2]).full_match(x) for x in EXCLUDE_FROM_BACKUP)
    coord.shares.folder.mkdir(parents=True)
    (coord.shares.folder / "x.jpg").write_bytes(b"1")
    await hass.config_entries.async_remove(coord.entry.entry_id)
    assert not coord.shares.folder.exists()


async def test_beeld_meteen_en_overal(coord, hass_client_no_auth, monkeypatch):
    """Klacht 24/12/2026: in een net gemaakt dossier moet het beeld meteen lopen, waar de kijker ook begint."""
    monkeypatch.setenv("FAKE_TEMPO", ".1")
    s, (key,) = await stil(coord, monkeypatch)
    m, sid, a = coord.shares, s["id"], s["start"] * 1000
    cl = await hass_client_no_auth()
    await binnen(cl, key, False)
    await beeld(cl, key, 1, a + 600_500, code=403)                                 # eerst de afspraken
    await call(cl, "accept", key)
    t = time.monotonic()
    x = await beeld(cl, key, 1, a + 600_500)
    assert time.monotonic() - t < 2 and x[0][:2] == (a + 600_000, 2000)
    assert b"hvc1" in x[0][2] and b"hev1" not in x[0][2] and x[0][2].endswith(b" 0")
    pos = a + 602_000                                                              # doorkijken zonder gat of dubbel stuk
    while pos < a + 612_000:
        for van, duur, _ in await beeld(cl, key, 1, pos, 5):
            assert van == pos
            pos += duur
    assert len(m._delen[sid]) == 1
    await beeld(cl, key, 1, a + 100_000)                                           # verspringen: het vorige deel stopt
    await asyncio.sleep(.2)
    assert [d.a for d in m._delen[sid]] == [s["start"] + 100]
    assert (await beeld(cl, key, 1, a + 604_000))[0][0] == a + 604_000             # wat binnen was blijft
    log = [x[1] for x in s["viewers"][0]["log"] if "video bekeken" in x[1]]
    assert len(log) == 3                                                           # drie keer ergens gaan kijken, geen regel per vraag
    for ch, ms in ((2, a), (1, a - 5000), (1, s["end"] * 1000 + 5000)):
        await beeld(cl, key, ch, ms, code=403)
    await m.close(sid)
    assert not coord.clips._slots._busy and not (m.folder / sid).exists()


async def test_twee_kijkers_een_replay(coord, hass_client_no_auth, monkeypatch):
    monkeypatch.setenv("FAKE_TEMPO", ".1")
    s, (k1, k2) = await stil(coord, monkeypatch, viewers=("Sam", "Noor"))
    a = s["start"] * 1000
    c1, c2 = await hass_client_no_auth(), await hass_client_no_auth()
    await binnen(c1, k1), await binnen(c2, k2)
    x, y = await asyncio.gather(beeld(c1, k1, 1, a + 50_000), beeld(c2, k2, 1, a + 51_000))
    assert x == y and len(coord.shares._delen[s["id"]]) == 1
    await beeld(c1, k1, 1, a + 500_000)                                            # Sam springt weg, Noor kijkt door
    assert (await beeld(c2, k2, 1, a + 52_000))[0][0] == a + 52_000
    assert len(coord.shares._delen[s["id"]]) == 2
    i1, i2 = await call(c1, "info", k1), await call(c2, "info", k2)
    assert i1["sleutel"] != i2["sleutel"]


async def test_stuk_zonder_opname(coord, hass_client_no_auth, monkeypatch):
    now = int(time.time())
    s, (key,) = await stil(coord, monkeypatch, start=now - 2100, end=now - 1200)   # geen opname van -1800 tot -1500
    cl = await hass_client_no_auth()
    d = await binnen(cl, key)
    rel = d["channels"][0]["opname"]
    assert len(rel) == 2 and 295 <= rel[1][0] - rel[0][1] <= 305
    r = await beeld(cl, key, 1, (now - 1700) * 1000)
    assert abs(r["geen"] - (now - 1500) * 1000) <= 2000
    x = await beeld(cl, key, 1, int(r["geen"]) + 100)
    assert x[0][0] <= r["geen"] + 100


async def test_kijker_krijgt_voorrang_op_klaarzetten(coord, hass_client_no_auth, monkeypatch):
    monkeypatch.setenv("FAKE_TEMPO", ".1")
    s, (key,) = await make(coord, dur=2400)
    cl = await hass_client_no_auth()
    await binnen(cl, key)
    m, sid = coord.shares, s["id"]
    t = time.monotonic()
    while sum(d.b > d.a for d in m._delen[sid]) < 3 and time.monotonic() - t < 15:
        await asyncio.sleep(.02)
    t = time.monotonic()
    x = await beeld(cl, key, 1, (s["start"] + 1500) * 1000)
    assert x[0][0] == (s["start"] + 1500) * 1000 and time.monotonic() - t < 2
    monkeypatch.setenv("FAKE_TEMPO", "0")
    await ready(coord, sid, sec=30)
    v = m.video[sid][1]
    gaten = [b[0] - sum(a) for a, b in zip(v, v[1:]) if b[0] - sum(a) >= 3000]
    assert len(gaten) == 1 and 295_000 < gaten[0] < 305_000, gaten                 # enkel waar er geen opname is
    p = m.progress(sid)
    assert not p["failed"] and p["done"] == p["total"]


async def test_voorrang_ook_als_alles_net_start(coord, hass_client_no_auth, monkeypatch):
    """Alle plaatsen bezet door delen die nog geen ffmpeg hebben: de kijker mag niet op het einde ervan wachten."""
    monkeypatch.setenv("FAKE_TEMPO", ".3")
    echt, traag = VigiClient.ensure_clock, {"s": 1.0}

    async def klok_traag(self):
        await asyncio.sleep(traag["s"])
        return await echt(self)
    s, (key, pauze, _p2, _p3) = await stil(coord, monkeypatch, viewers=("Sam", "Noor", "Lou", "Eli"))
    m, sid, a = coord.shares, s["id"], s["start"]
    monkeypatch.setattr(VigiClient, "ensure_clock", klok_traag)
    slots = coord.clips._slots
    taken = []

    async def werk(van):
        await slots.acquire(op._Job())
        try:
            await m._haal(s, m.prep[sid], op.Deel(1, van, van + 100))
        finally:
            slots.release()
    taken = [asyncio.ensure_future(werk(a + i * 100)) for i in range(3)]
    await asyncio.sleep(.1)
    assert slots._busy == 3 and all(d.proc is None for d in m._delen[sid])
    traag["s"] = 0
    cl = await hass_client_no_auth()
    await binnen(cl, key)
    t = time.monotonic()
    assert (await beeld(cl, key, 1, (a + 900) * 1000))[0][0] == (a + 900) * 1000
    assert time.monotonic() - t < 4
    await asyncio.gather(*taken)
    # drie kijkers op pauze houden de plaatsen niet bezet voor een vierde
    monkeypatch.setattr(op, "STIL_S", .5)
    for i, v in enumerate(s["viewers"][1:]):
        await m.stukken(s, v["id"], 1, (a + 400 + i * 130) * 1000, 1)
    await asyncio.sleep(.6)
    t = time.monotonic()
    assert (await beeld(cl, key, 1, (a + 1000) * 1000))[0][0] == (a + 1000) * 1000
    assert time.monotonic() - t < 4


async def test_bekijken_zoals_een_kijker(hass, coord, hass_ws_client, hass_client_no_auth, hass_admin_user, klok):
    s, _ = await make(coord)
    await ready(coord, s["id"])
    ws = await hass_ws_client(hass)

    async def vraag(i):
        await ws.send_json({"id": i, "type": f"{DOMAIN}/share/action", "share_id": s["id"], "action": "preview"})
        return await ws.receive_json()
    key = {"token": (await vraag(1))["result"]["keys"][0]["token"]}
    a, b = await hass_client_no_auth(), await hass_client_no_auth()
    assert not (await call(a, "info", key))["accepted"]                            # geen code nodig
    assert (await call(a, "accept", key))["preview"]
    assert await beeld(a, key, 1, s["start"] * 1000)
    await call(b, "info", key, code=403)                                           # een keer te gebruiken
    klok.extra = sh.PREVIEW_S + 5
    await call(a, "info", key, code=403)
    klok.extra = 0
    await vraag(2)
    assert len(s["viewers"]) == 2                                                  # de vorige is vervangen
    hass_admin_user.groups = []
    assert (await vraag(3))["error"]["code"] == "unauthorized"


def test_rekenen_met_stukken():
    assert op.aftrekken([(0, 100)], [(10, 20), (50, 200)], 1) == [(0, 10), (20, 50)]
    assert op.aftrekken([(0, 100)], [(2, 99)], 3) == []
    assert op.aftrekken([(0, 100)], [(0, 60), (40, 70)], 1) == [(70, 100)]
    assert op.samen([(5, 9), (0, 5), (12, 14)], 0) == [[0, 9], [12, 14]]


async def test_overzicht_eerst(hass, coord, monkeypatch):
    """Eerst losse foto's over het hele venster, dan pas de volledige delen (klacht "laden is traag", 24/12/2026)."""
    volgorde = []
    grab, haal = coord.shares._grab, coord.shares._haal

    async def _g(sid, ch, ts, end):
        volgorde.append(("los", ts))
        return await grab(sid, ch, ts, end)

    async def _e(s, p, deel):
        volgorde.append(("deel", deel.a))
        return await haal(s, p, deel)
    monkeypatch.setattr(coord.shares, "_grab", _g)
    monkeypatch.setattr(coord.shares, "_haal", _e)
    s, _ = await make(coord, dur=1200)
    await ready(coord, s["id"])
    soort = [x[0] for x in volgorde]
    los = [t for x, t in volgorde if x == "los"]
    assert soort.index("deel") >= len(los) - op.WORKERS and len(los) == 60
    kwart = sorted(los[:15])                            # na een kwart van de losse foto's is heel het venster al grof bekeken
    assert kwart[0] == s["start"] and max(b - a for a, b in zip(kwart, kwart[1:])) <= 100
    # met een vermoedelijk tijdstip komt dat eerst
    s["hint"] = s["start"] + 900
    coord.shares.video[s["id"]][1] = []
    over = coord.shares._overview(s)
    assert all(abs(t - s["hint"]) <= 60 for _, t, _ in over[-5:])


async def test_overzicht_mislukt_dan_gewoon_verder(coord, monkeypatch):
    async def _g(*a):
        return False
    monkeypatch.setattr(coord.shares, "_grab", _g)
    s, _ = await make(coord)
    await ready(coord, s["id"])
    p = coord.shares.progress(s["id"])
    assert p["done"] == p["total"] and not p["failed"] and coord.clips._slots._busy == 0


async def test_strook_met_kleine_fotos(hass, coord, hass_client_no_auth):
    s, keys = await make(coord)
    await ready(coord, s["id"])
    cl = await hass_client_no_auth()
    await call(cl, "open", keys[0], {"code": keys[0]["code"]})
    ts = coord.shares.frames[s["id"]][1][:8]
    assert (await cl.post(f"{K}/strookfoto", json={"channel": 1, "ts": ts}, headers={"X-Kijk": keys[0]["token"]})).status == 403   # eerst akkoord
    await call(cl, "accept", keys[0])

    async def strook(data):
        return await cl.post(f"{K}/strookfoto", json=data, headers={"X-Kijk": keys[0]["token"]})
    r = await strook({"channel": 1, "ts": ts})
    assert r.status == 200 and "no-store" in r.headers["Cache-Control"]
    im = Image.open(io.BytesIO(await r.read())).convert("RGB")
    assert im.size == (sh.STRIP_W * sh.STRIP_COLS, sh.STRIP_H * 2)
    for i in range(8):                                  # elke kleine foto draagt het watermerk
        x, y = i % sh.STRIP_COLS * sh.STRIP_W, i // sh.STRIP_COLS * sh.STRIP_H
        assert len(im.crop((x, y, x + sh.STRIP_W, y + sh.STRIP_H)).getcolors(99999)) > 20
    await strook({"channel": 1, "ts": ts})
    assert len([x for x in s["viewers"][0]["log"] if "kleine foto" in x[1]]) == 1
    for fout in ({"channel": 1, "ts": [5]}, {"channel": 2, "ts": ts}, {"channel": 1, "ts": []},
                 {"channel": 1, "ts": coord.shares.frames[s["id"]][1][:31]}):
        assert (await strook(fout)).status == 404
    assert (await strook({"channel": 1, "ts": "x"})).status in (400, 403)
