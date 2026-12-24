"""Koppeling met de planning (koppeling.py): ophalen, dossier maken op aanvraag en de stand die altijd aankomt."""
import asyncio
import json
import time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from custom_components.btechnics_vigi import koppeling as kp
from custom_components.btechnics_vigi import shares as sh
from custom_components.btechnics_vigi.const import CONF_KOPPEL_TOKEN, CONF_KOPPEL_URL, DOMAIN
from tests.test_shares import U, coord, klok, make  # noqa: F401  fixtures

GEHEIM = "test-geheim-van-minstens-24-tekens"
K1, K2 = "a" * 32, "b" * 32


class Planning:
    """Antwoordt zoals src/server/19x-meldingen-camera.js in de planning."""
    def __init__(self):
        self.rijen = {k: {"koppel": k, "dag": "2026-12-19", "plek": "cafe-toog", "moment": "Avond", "dossier": ""} for k in (K1, K2)}
        self.status, self.posts, self.gets, self.extra = None, [], 0, {}

    async def h(self, r):
        if self.status:
            return web.json_response({"ok": False}, status=self.status, headers={"Location": "/elders"})
        if r.headers.get("X-Koppel-Token") != GEHEIM:
            return web.json_response({"ok": False}, status=401)
        if r.method == "GET":
            self.gets += 1
            return web.json_response({"ok": True, "koppelingen": [{**{k: v for k, v in x.items() if k != "dossier"}, **self.extra}
                                                                  for x in self.rijen.values() if not x["dossier"]]})
        b = await r.json()
        self.posts.append(b)
        x = self.rijen.get(b["koppel"])
        if not x:
            return web.json_response({"ok": False}, status=404)
        if x["dossier"] not in ("", b["dossier"]):
            return web.json_response({"ok": False}, status=409)
        x["dossier"] = b["dossier"]
        x["stand"] = b["stand"]
        return web.json_response({"ok": True})


@pytest.fixture
async def plan(socket_enabled, coord):  # noqa: F811
    p = Planning()
    app = web.Application()
    app.router.add_route("*", kp.PAD, p.h)
    app.router.add_get("/elders", p.h)
    srv = TestServer(app)
    await srv.start_server()
    coord.koppeling.basis, coord.koppeling._token = f"http://127.0.0.1:{srv.port}", GEHEIM
    yield p
    await srv.close()


async def wacht(f):
    for _ in range(500):
        if f():
            return
        await asyncio.sleep(0.02)
    assert f()


async def test_aanvraag_wordt_dossier_en_stand_komt_aan(hass, coord, plan):  # noqa: F811
    k = coord.koppeling
    plan.extra = {"naam": "Jan", "tekst": "geheim"}
    lijst = await k.lijst()
    assert [a["koppel"] for a in lijst] == [K1, K2] and lijst[0]["channels"] == []
    assert "Jan" not in json.dumps(lijst) and "geheim" not in json.dumps(lijst), "enkel de afgesproken velden"
    s, _ = await make(coord, koppel=K1, channels=[2])
    await wacht(lambda: plan.posts)
    p = plan.posts[0]
    assert set(p) == {"koppel", "dossier", "stand", "op"} and p["dossier"] == s["id"] and p["stand"] == "klaar" and p["op"].endswith("Z")
    await wacht(lambda: not k.uit)
    lijst = await k.lijst()
    assert [a["koppel"] for a in lijst] == [K2] and lijst[0]["channels"] == [2], "camera's van de vorige keer bij dezelfde plek"
    v = coord.shares.admin_view(s)
    assert v["gekoppeld"] and "koppel" not in v
    assert any("op aanvraag" in r["what"] for r in coord.shares.register)
    await coord.shares.close(s["id"], who="Matthias")
    await wacht(lambda: plan.rijen[K1].get("stand") == "gesloten")


def leeg(coord, monkeypatch, kanalen):
    """De recorder heeft geen opnames voor deze camera's."""
    echt = coord.client.record_search

    async def zoek(ch, day):
        return [] if ch in kanalen else await echt(ch, day)
    monkeypatch.setattr(coord.client, "record_search", zoek)


async def test_zonder_beelden_nooit_klaar_en_aanvraag_terug_open(hass, coord, plan, monkeypatch):  # noqa: F811
    """Melding 24/12/2026: de planning toonde Klaar bij een dossier zonder opnames."""
    from tests.test_shares import ready
    k, m = coord.koppeling, coord.shares
    await k.lijst()
    with monkeypatch.context() as mp:
        leeg(coord, mp, {1, 2})
        s, _ = await make(coord, koppel=K1, channels=[1, 2])
        await ready(coord, s["id"], "fout")
        assert m.progress(s["id"])["error"] == "Geen opnames in dit venster." and m.progress(s["id"])["zonder"] == [1, 2]
        await m.restart_prep(s["id"])                    # opnieuw proberen helpt niet
        await ready(coord, s["id"], "fout")
        await asyncio.sleep(0.1)
        assert not plan.posts and not k.uit
        assert m.admin_view(s)["koppel_klaar"] is False
        assert [a["koppel"] for a in await k.lijst()] == [K2], "zolang het dossier open is, geen tweede"
        await m.close(s["id"], who="Matthias")
        await asyncio.sleep(0.1)
        assert not plan.posts, "niets gemeld, dus ook geen gesloten"
    assert [a["koppel"] for a in await k.lijst()] == [K1, K2]
    s2, _ = await make(coord, koppel=K1)
    await wacht(lambda: plan.rijen[K1].get("stand") == "klaar")
    assert plan.rijen[K1]["dossier"] == s2["id"]
    await m.delete(s["id"], "Matthias")                  # het oude verslag wissen raakt het nieuwe dossier niet
    await asyncio.sleep(0.1)
    assert plan.rijen[K1]["stand"] == "klaar"


async def test_deel_van_de_cameras_heeft_beelden(hass, coord, plan, monkeypatch):  # noqa: F811
    await coord.koppeling.lijst()
    leeg(coord, monkeypatch, {2})
    s, _ = await make(coord, koppel=K1, channels=[1, 2])
    await wacht(lambda: plan.rijen[K1].get("stand") == "klaar")
    p = coord.shares.progress(s["id"])
    assert p["state"] == "klaar" and p["zonder"] == [2]


async def test_klaar_pas_na_het_klaarzetten_en_een_keer(hass, coord, plan):  # noqa: F811
    from tests.test_shares import ready
    m = coord.shares
    await coord.koppeling.lijst()
    s, _ = await make(coord, koppel=K1)
    assert m.progress(s["id"])["state"] == "bezig" and not plan.posts and not coord.koppeling.uit
    await wacht(lambda: plan.posts)
    assert m.progress(s["id"])["state"] == "klaar"
    await m.restart_prep(s["id"])
    await ready(coord, s["id"])
    # een dossier van voor 0.12.2 was al gemeld
    s.pop("koppel_klaar")
    await m.restart_prep(s["id"])
    await ready(coord, s["id"])
    await asyncio.sleep(0.1)
    assert len(plan.posts) == 1
    await m.close(s["id"])
    await wacht(lambda: plan.rijen[K1].get("stand") == "gesloten")


async def test_gestopt_tijdens_het_klaarzetten(hass, coord, plan):  # noqa: F811
    await coord.koppeling.lijst()
    s, _ = await make(coord, koppel=K1)
    await coord.shares.close(s["id"], who="Matthias")
    await asyncio.sleep(0.2)
    assert not plan.posts and [a["koppel"] for a in await coord.koppeling.lijst()] == [K1, K2]


async def test_aanvraag_vers_nagekeken_voor_het_maken(hass, coord, plan):  # noqa: F811
    """Audit 24/12/2026: na een herstart met het formulier nog open, of als de planning ze intussen weghaalde."""
    k = coord.koppeling
    assert not k.aanvragen                               # net herstart, niemand opende het tabblad al
    s, _ = await make(coord, koppel=K1)
    assert s["koppel"] == K1
    await k.lijst()
    del plan.rijen[K2]                                   # weggehaald in de planning, de lijst hier is nog oud
    with pytest.raises(sh.ShareError, match="bestaat niet meer"):
        await make(coord, koppel=K2)
    assert len(coord.shares.shares) == 1


async def test_een_aanvraag_geeft_nooit_twee_dossiers(hass, coord, plan):  # noqa: F811
    await coord.koppeling.lijst()
    r = await asyncio.gather(make(coord, koppel=K1), make(coord, koppel=K1), return_exceptions=True)
    assert sum(isinstance(x, sh.ShareError) for x in r) == 1 and len(coord.shares.shares) == 1
    with pytest.raises(sh.ShareError):
        await make(coord, koppel="c" * 32)
    await wacht(lambda: plan.posts)
    s, _ = await make(coord)                       # een gewoon dossier stuurt niets
    await coord.shares.close(s["id"])
    await wacht(lambda: not coord.koppeling.uit)
    assert {p["koppel"] for p in plan.posts} == {K1}


@pytest.mark.parametrize("status", [500, 401, 503, 302, 400])
async def test_storing_stand_blijft_wachten_ook_na_herstart(hass, coord, plan, status, monkeypatch, caplog):  # noqa: F811
    k = coord.koppeling
    await k.lijst()
    plan.status = status
    s, _ = await make(coord, koppel=K1)
    await wacht(lambda: k.uit.get(K1, {}).get("keer") == 1)
    await k._tik()
    assert k.uit[K1]["keer"] == 1, "niet meteen opnieuw"
    assert k.fout_stand and GEHEIM not in k.fout_stand + caplog.text
    await coord.shares.delete(s["id"], "Matthias")       # het dossier is weg, de stand nog niet aangekomen
    await wacht(lambda: k.uit[K1]["keer"] == 1 and k.uit[K1]["stand"] == "gesloten")
    k2 = kp.Koppeling(hass, coord)
    await k2.async_load()
    assert k2.uit[K1]["stand"] == "gesloten" and k2.uit[K1]["dossier"] == s["id"]
    k2.basis, k2._token, plan.status = k.basis, GEHEIM, None
    k2.uit[K1]["na"] = 0
    await k2._tik()
    assert plan.rijen[K1]["stand"] == "gesloten" and not k2.uit and k2.fout_stand is None


@pytest.mark.parametrize("wat", ["weg", "ander"])
async def test_koppeling_weggehaald_stopt_met_proberen(hass, coord, plan, wat):  # noqa: F811
    k = coord.koppeling
    await k.lijst()
    s, _ = await make(coord, koppel=K1)
    if wat == "weg":                     # tijdens het klaarzetten
        plan.rijen.pop(K1)
    else:
        plan.rijen[K1]["dossier"] = "iets-anders"
    await wacht(lambda: plan.posts and not k.uit)
    assert s["koppel_weg"] and s["state"] == "open"
    n = len(plan.posts)
    await coord.shares.close(s["id"])
    await asyncio.sleep(0.1)
    assert len(plan.posts) == n


async def test_verlopen_dossier_meldt_zich_gesloten(hass, coord, plan, klok):  # noqa: F811
    await coord.koppeling.lijst()
    await make(coord, koppel=K1, hours=1)
    await wacht(lambda: plan.posts)
    klok.extra = 3700
    await coord.shares._tick()
    await wacht(lambda: plan.rijen[K1].get("stand") == "gesloten")


async def test_ophalen_onbereikbaar_en_rommel(hass, coord, plan):  # noqa: F811
    k = coord.koppeling
    await k.lijst()
    await k.lijst()
    assert plan.gets == 1, "hoogstens een keer per 15 s"
    plan.status, k._gehaald = 500, 0
    assert len(await k.lijst()) == 2 and "500" in k.fout
    plan.status, k._gehaald, plan.extra = None, 0, {"koppel": "../../x"}
    assert await k.lijst() == [] and k.fout is None
    plan.extra, k._gehaald = {"plek": "<b>", "moment": "<script>" * 20}, 0
    a = (await k.lijst())[0]
    assert a["plek"] == "" and "<" not in a["moment"] and len(a["moment"]) <= 40


async def test_uit_zonder_instelling(hass, coord, hass_ws_client):  # noqa: F811
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "btechnics_vigi/koppeling"})
    assert (await ws.receive_json())["result"] == {"aan": False, "aanvragen": [], "fout": None, "wacht": 0}


async def test_enkel_beheerders(hass, coord, plan, hass_ws_client, hass_read_only_access_token):  # noqa: F811
    ws = await hass_ws_client(hass, hass_read_only_access_token)
    await ws.send_json_auto_id({"type": "btechnics_vigi/koppeling"})
    assert not (await ws.receive_json())["success"]
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "btechnics_vigi/koppeling"})
    r = (await ws.receive_json())["result"]
    assert r["aan"] and len(r["aanvragen"]) == 2 and GEHEIM not in json.dumps(r)
    now = int(time.time())
    await ws.send_json_auto_id({"type": "btechnics_vigi/share/create", "title": "Opzoeking", "reason": "Aanvraag", "channels": [1],
                                "start": now - 3600, "end": now - 3000, "viewers": ["Sam"], "koppel": K1})
    assert (await ws.receive_json())["result"]["share"]["gekoppeld"]


@pytest.mark.parametrize("t,uit", [("planning.voorbeeld.be", "https://planning.voorbeeld.be"), (" https://p.be/pad?x=1 ", "https://p.be"),
                                   ("http://p.be", None), ("https://u:p@p.be", None), ("https://", None), ("ftp://p.be", None)])
def test_adres(t, uit):
    if uit:
        assert kp.adres(t) == uit
    else:
        with pytest.raises(kp.KoppelError):
            kp.adres(t)


async def test_instellen(hass, coord, plan, monkeypatch):  # noqa: F811
    from custom_components.btechnics_vigi import config_flow as cf
    gezien = []

    async def vraag(h, basis, token, body=None):
        gezien.append((basis, token))
        if token != GEHEIM:
            raise kp.KoppelError("koppel_geheim", "x", 401)
        return {"ok": True}
    monkeypatch.setattr(cf, "vraag", vraag)
    e, basis = coord.entry, {"events": False, "camera_entities": False}

    async def zet(**kw):
        f = await hass.config_entries.options.async_init(e.entry_id)
        assert GEHEIM not in str(f), "het geheim komt nooit terug naar het scherm"
        r = await hass.config_entries.options.async_configure(f["flow_id"], {**basis, **kw})
        await hass.async_block_till_done()
        return r
    assert (await zet(koppel_url="http://p.be", koppel_token=GEHEIM))["errors"] == {CONF_KOPPEL_URL: "koppel_adres"}
    assert (await zet(koppel_url="p.be", koppel_token="kort"))["errors"] == {CONF_KOPPEL_TOKEN: "koppel_kort"}
    assert (await zet(koppel_url="p.be", koppel_token="x" * 30))["errors"] == {CONF_KOPPEL_TOKEN: "koppel_geheim"}
    assert (await zet(koppel_url="p.be", koppel_token=GEHEIM))["type"] == "create_entry"
    assert e.options[CONF_KOPPEL_URL] == "https://p.be" and hass.data[DOMAIN][e.entry_id].koppeling.aan
    n = len(gezien)
    assert (await zet(koppel_url="https://p.be"))["type"] == "create_entry" and len(gezien) == n and e.options[CONF_KOPPEL_TOKEN] == GEHEIM
    assert (await zet(koppel_url="https://ander.be"))["errors"] == {CONF_KOPPEL_TOKEN: "koppel_kort"} and len(gezien) == n, "geheim nooit naar een nieuw adres"
    assert (await zet())["type"] == "create_entry"
    assert CONF_KOPPEL_TOKEN not in e.options and not hass.data[DOMAIN][e.entry_id].koppeling.aan


async def test_stoppen_sluit_meteen_af_ook_als_de_planning_hapert(hass, coord, plan, hass_ws_client, hass_client_no_auth, monkeypatch):  # noqa: F811
    """Melding 24/12/2026, dossier stoppen: kijker eruit, beelden weg en bewaard, wat de koppeling ook doet."""
    from custom_components.btechnics_vigi.websocket import async_register_ws
    from tests.test_shares import call, ready
    async_register_ws(hass)
    ws = await hass_ws_client(hass)
    m = coord.shares
    await coord.koppeling.lijst()
    s, (key,) = await make(coord, koppel=K1)
    sid = s["id"]
    await ready(coord, sid)
    http = await hass_client_no_auth()
    await call(http, "open", key, {"code": key["code"]})
    await call(http, "info", key)

    async def stuk(*_a):
        raise OSError("schijf")
    monkeypatch.setattr(coord.koppeling, "stand", stuk)
    await ws.send_json({"id": 1, "type": f"{DOMAIN}/share/action", "share_id": sid, "action": "close"})
    r = await ws.receive_json()
    assert r["success"] and not r["result"]["share"]["open"]
    await call(http, "info", key, code=403)
    assert not (m.folder / sid).exists()
    nieuw = sh.ShareManager(hass, coord, m.folder)
    await nieuw.async_load()
    assert nieuw.shares[sid]["state"] == "gestopt"
    await nieuw.stop_all()
