"""Fouten uit de audit van 24/12/2026 (vraag Matthias: "zorg dat het verhaal werkt")."""
import asyncio
import json
import time

import pytest

from custom_components.btechnics_vigi import messages
from custom_components.btechnics_vigi import shares as sh
from custom_components.btechnics_vigi.const import DOMAIN
from tests.test_shares import K, U, call, coord, klok, make, ready, wa  # noqa: F401  fixtures


async def test_afgeremd_adres_blokkeert_geen_geldige_link(coord, hass_client_no_auth):  # noqa: F811
    """Iedereen in het cafe heeft hetzelfde adres: een oude link mag de anderen niet buitensluiten."""
    _s, (key,) = await make(coord)
    cl = await hass_client_no_auth()
    for _ in range(25):
        await cl.post(f"{K}/info", json={}, headers={"X-Kijk": "oude-link"})
    assert "geduld" in (await call(cl, "info", {"token": "oude-link"}, code=403))["error"]
    await call(cl, "open", key, {"code": key["code"]})


async def test_foute_codes_melding_en_geen_nutteloze_code(hass, coord, wa, hass_client_no_auth, klok):  # noqa: F811
    m = coord.shares
    await m.messenger.async_set("Een", "0470123456")
    s, (key,) = await make(coord, viewers=(), contacts=[m.messenger.contacts[0]["id"]])
    v, cl = s["viewers"][0], await hass_client_no_auth()
    v["sent"] = 1
    assert not (await call(cl, "info", key, code=403))["gevraagd"]
    await call(cl, "code", key)
    assert (await call(cl, "info", key, code=403))["gevraagd"], "na herladen moet het codeveld er staan"
    fout = "000000" if "000000" not in wa[0][1] else "111111"
    for _ in range(sh.TRIES):
        r = await call(cl, "open", key, {"code": fout}, 403)
    assert "Probeer opnieuw over" in r["error"], "de vijfde fout zegt meteen hoelang je wacht"
    klok.extra = 120
    assert "Probeer opnieuw over" in (await call(cl, "code", key, code=403))["error"] and len(wa) == 1
    klok.extra = sh.LOCK_S + 5
    await call(cl, "code", key)
    assert len(wa) == 2
    v["fails_total"] = sh.TRIES_TOTAL - 1
    assert "nieuwe link" in (await call(cl, "open", key, {"code": fout}, 403))["error"]


async def test_trage_whatsapp_laat_de_kijker_niet_vastzitten(hass, coord, monkeypatch, hass_client_no_auth):  # noqa: F811
    monkeypatch.setattr(messages, "SEND_TIMEOUT_S", .1)
    uit = []

    async def stuur(c):
        uit.append(c.data["message"])
        await asyncio.sleep(.5)
    hass.services.async_register("whatsapp", "send_message", stuur)
    m = coord.shares
    await m.messenger.async_set("Een", "0470123456")
    s, _ = await make(coord, viewers=(), contacts=[m.messenger.contacts[0]["id"]])
    with pytest.raises(sh.ShareError, match="aankwam"):
        await m.send_link(s["id"], s["viewers"][0]["id"], "", "https://ha.example")
    key = {"token": next(x for x in uit[0].split() if "/kijk#" in x).split("#")[1]}
    assert (await call(await hass_client_no_auth(), "info", key, code=403))["wa"]


async def test_logboek_van_ha_zonder_titel_of_namen(hass, coord, hass_client_no_auth):  # noqa: F811
    uit = []
    hass.bus.async_listen("logbook_entry", lambda e: uit.append(json.dumps(dict(e.data))))
    s, (key,) = await make(coord, ("Sam Peeters",))
    await call(await hass_client_no_auth(), "open", key, {"code": key["code"]})
    await coord.shares.close(s["id"], who="Matthias")
    await hass.async_block_till_done()
    assert len(uit) == 3 and all(s["id"] in x for x in uit)
    assert not [x for x in uit if "Diefstal" in x or "Sam" in x or "Matthias" in x]
    assert {"Sam Peeters", "Matthias"} <= {r["who"] for r in coord.shares.register}


async def test_opruimen_wist_nooit_een_net_gemaakt_dossier(hass, coord):  # noqa: F811
    m = coord.shares
    rest = m.folder / "oud"
    rest.mkdir(parents=True)
    s, _ = await make(coord)
    await ready(coord, s["id"])
    await hass.async_add_executor_job(m._sweep)
    assert not rest.exists() and list((m.folder / s["id"]).rglob("*.mp4"))


async def test_beeld_vragen_terwijl_het_dossier_stopt(coord, hass_client_no_auth, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FAKE_SLOW", "1.5")
    s, (key,) = await make(coord, dur=1200)
    cl = await hass_client_no_auth()
    await call(cl, "open", key, {"code": key["code"]})
    await call(cl, "accept", key)
    vragen = [asyncio.create_task(cl.post(f"{K}/beeld", json={"channel": 1, "ms": (s["start"] + q) * 1000}, headers={"X-Kijk": key["token"]}))
              for q in (100, 500, 900)]
    await asyncio.sleep(.2)
    await coord.shares.close(s["id"])
    for r in await asyncio.wait_for(asyncio.gather(*vragen), 5):       # niet 20 s laten wachten
        assert r.status == 403 and (await r.json())["gone"]
    await asyncio.sleep(.3)
    assert not (coord.shares.folder / s["id"]).exists() and not coord.clips._slots._busy
    coord.shares._begin_spoed(s, "x", 1, s["start"] * 1000)      # een late vraag begint niets meer


async def test_voorbeeld_neemt_geen_plaats_van_een_kijker(coord):  # noqa: F811
    s, _ = await make(coord, [f"K{i}" for i in range(sh.MAX_VIEWERS - 1)])
    await coord.shares.preview(s["id"], U)
    await coord.shares.add_viewer(s["id"], "Laatste")
    with pytest.raises(sh.ShareError, match="Maximaal"):
        await coord.shares.add_viewer(s["id"], "Te veel")
