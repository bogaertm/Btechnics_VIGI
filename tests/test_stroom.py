"""Snelle stroom (stroom.py): meteen doorgeven, plaatsen op de recorder, stoppen en rechten."""
import asyncio
import os
import sys
import time

from custom_components.btechnics_vigi.stroom import FastStreams

from .test_shares import coord  # noqa: F401  fixture

NEP = '''#!%s
import sys, time, os
a = sys.argv
if os.path.exists(%r): sys.stderr.write("kapot"); sys.exit(1)
o = sys.stdout.buffer
o.write(b"....ftypmoovhev1...."); o.flush(); time.sleep(.1); o.write(b"moof" + b"x" * 100); o.flush()
t = float(a[a.index("-t") + 1]) if "-t" in a else 60
e = time.time() + t
while time.time() < e: o.write(b"mdat" * 50); o.flush(); time.sleep(.05)
'''


def nep(coord, tmp_path):  # noqa: F811
    run, stuk = tmp_path / "ffnep", tmp_path / "stuk"
    run.write_text(NEP % (sys.executable, str(stuk)))
    os.chmod(run, 0o755)
    coord.fast = FastStreams(lambda: str(run), coord.clips._slots.poke)
    return stuk


async def tot(f, sec=4):
    t = time.monotonic()
    while not f() and time.monotonic() - t < sec:
        await asyncio.sleep(0.02)
    assert f()


async def test_stroom(hass, coord, hass_client, hass_client_no_auth, hass_admin_user, tmp_path):  # noqa: F811
    stuk = nep(coord, tmp_path)
    cl = await hass_client()
    u = f"/api/btechnics_vigi/stroom/{coord.entry.entry_id}"
    now = int(time.time())
    assert (await (await hass_client_no_auth()).get(f"{u}/1")).status == 401
    # een opname: kop met hvc1, meteen de eerste stukken en vanzelf klaar
    r = await cl.get(f"{u}/1?start={now - 900}&end={now - 899}")
    body = await r.read()
    assert r.status == 200 and b"hvc1" in body and b"hev1" not in body and coord.fast.replays == 0
    # livebeeld telt niet als replay; de browser haakt af en ffmpeg stopt
    r = await cl.get(f"{u}/1")
    await r.content.read(50)
    assert len(coord.fast._active) == 1 and coord.fast.replays == 0
    r.close()
    await tot(lambda: not coord.fast._active)
    # een ander moment kiezen stopt de vorige replay van dezelfde gebruiker
    a = await cl.get(f"{u}/1?start={now - 900}&end={now - 840}")
    await a.content.read(50)
    b = await cl.get(f"{u}/1?start={now - 800}&end={now - 740}")
    await b.content.read(50)
    assert b.status == 200 and coord.fast.replays == 1
    assert coord.clips._slots._capacity() == 3         # 4 plaatsen op de recorder, 1 voor de stroom
    b.close()
    a.close()
    await tot(lambda: not coord.fast._active)
    for q in ("start=5", f"start={now}&end={now - 5}", f"start=1&end={now}", "start=x&end=y"):
        assert (await cl.get(f"{u}/1?{q}")).status == 400
    assert (await cl.get(f"{u}/9")).status == 404
    stuk.touch()
    assert (await cl.get(f"{u}/1")).status == 503 and not coord.fast._active
    stuk.unlink()
    hass_admin_user.groups = []
    assert (await cl.get(f"{u}/1")).status == 403


async def test_stroom_stopt_bij_afsluiten(hass, coord, hass_client, tmp_path):  # noqa: F811
    nep(coord, tmp_path)
    cl = await hass_client()
    r = await cl.get(f"/api/btechnics_vigi/stroom/{coord.entry.entry_id}/1")
    await r.content.read(50)
    await coord.fast.stop_all()
    await asyncio.sleep(0.3)
    assert not coord.fast._active
