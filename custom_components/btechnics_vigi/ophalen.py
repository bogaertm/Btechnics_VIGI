"""Beelden van een dossier van de recorder halen: doorlopende video en een foto per 2 seconden (deel van ShareManager).

Waarom video (24/12/2026, klacht Matthias "alles verspringt"): foto's om de 2 s geven geen vloeiend beeld, en in een net
gemaakt dossier staan er pas losse foto's. De stroom wordt nu ongewijzigd bewaard in stukjes van een sleutelbeeld tot het
volgende (ca. 2 s). Dat kost de Pi bijna niets, en de kijker kan overal in het venster starten:
- staat het stukje er al, dan gaat het meteen naar de kijker, aan elke snelheid en voor meerdere kijkers tegelijk;
- anders begint er meteen een replay op die plaats (spoed) en krijgt de kijker elk stukje zodra het af is.
De recorder speelt altijd op normale snelheid en kent max 4 replays. Voorrang: wie als beheerder een opname bekijkt,
dan een kijker die wacht, dan het klaarzetten.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
from bisect import bisect_right, insort
from datetime import datetime, timedelta

from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .api import VigiError
from .clips import _BUSY_RE, _mask
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
WIDTH = 1280
STEP_S = 1.8                       # minstens zoveel tussen twee foto's: elk sleutelbeeld (om de 2 s bij deze camera's)
PIECE_S = 120
WORKERS = 3
OVER_S = 20                        # overzicht vooraf: een foto om de zoveel tijd, elk met een eigen korte replay (ca. 1 s)
OVER_MAX = 300                     # niet meer dan dit, anders duurt het overzicht langer dan het nut heeft
HOLE_S = 3                         # kleiner gat tussen twee delen: niet de moeite, de speler springt erover
TAIL_S = 20                        # de lijst van de recorder loopt soms iets verder dan het laatste beeld
WAIT_S = 20                        # zo lang wacht een vraag van een kijker op het eerste stukje
STIL_S = 6                         # kijker die zolang niets vroeg (pauze, weg; wie speelt vraagt om de 2 s): zijn replay mag stoppen voor een andere kijker
NEAR_S = 5                         # een lopend deel dat er binnen deze tijd is: geen aparte replay
MIN_FREE = 10_000_000_000          # zoveel blijft er altijd vrij op de schijf van Home Assistant
MAX_BYTES = 12_000_000_000         # alle dossiers samen


class _Spoed:
    """Een kijker wacht op beeld: voor het klaarzetten, na wie zelf een opname bekijkt."""
    prio = 1


class _Job:
    """Plaats op de recorder vragen met de laagste voorrang (na bekijken en vooraf ophalen)."""
    prio = 2


class Deel:
    """Een lopende replay: kanaal, van en tot (s), en tot waar het beeld al binnen is (ms)."""

    def __init__(self, ch: int, a: int, b: int, spoed: str | None = None) -> None:
        self.ch, self.a, self.b, self.spoed = ch, a, b, spoed
        self.pos = a * 1000
        self.weg = False             # plaats afgestaan of niet meer nodig
        self.proc: asyncio.subprocess.Process | None = None
        self.sinds = time.monotonic()

    def stop(self) -> None:
        self.weg = True
        _stop(self.proc)


def _stop(proc: asyncio.subprocess.Process | None) -> None:
    """ffmpeg stoppen; het kan net zelf geeindigd zijn, ook als returncode dat nog niet weet."""
    if proc and proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass


def aftrekken(delen: list[tuple[int, int]], bezet: list[tuple[int, int]], klein: int) -> list[tuple[int, int]]:
    """Wat van delen overblijft na bezet, zonder resten korter dan klein."""
    out = []
    bezet = sorted(bezet)
    for a, b in delen:
        for x, y in bezet:
            if y <= a or x >= b:
                continue
            if x - a >= klein:
                out.append((a, x))
            a = max(a, y)
            if a >= b:
                break
        if b - a >= klein:
            out.append((a, b))
    return out


def samen(stukken: list[tuple[int, int]], gat: int) -> list[list[int]]:
    """Aansluitende stukken [begin, einde] samenvoegen."""
    out: list[list[int]] = []
    for a, b in sorted(stukken):
        if out and a - out[-1][1] <= gat:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


class Ophalen:
    """Verwacht van de klasse eronder: hass, coord, folder, is_open(), get(), _save(), _notify() en _klaargezet()."""

    def _init_ophalen(self) -> None:
        self.frames: dict[str, dict[int, list[int]]] = {}
        self.video: dict[str, dict[int, list[tuple[int, int]]]] = {}   # stukjes: begin en duur in ms
        self.parts: dict[str, dict[int, list[list[int]]]] = {}         # wat er opgenomen is binnen het venster
        self.prep: dict[str, dict] = {}                                # voortgang in seconden beeld
        self._dood: dict[str, dict[int, list[tuple[int, int]]]] = {}   # lukt niet of bestaat niet
        self._delen: dict[str, list[Deel]] = {}
        self._plek: dict[str, dict[str, tuple[int, int, float]]] = {}  # waar een kijker nu kijkt
        self._bij: dict[str, asyncio.Event] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._spoed: dict[str, set[asyncio.Task]] = {}

    # ---------- starten en stoppen ----------
    @callback
    def _start_prep(self, s: dict) -> None:
        sid, chs = s["id"], [c["channel"] for c in s["channels"]]
        self.prep[sid] = {"state": "bezig", "total": 0, "failed": 0, "error": None, "tries": {}}
        self.frames[sid] = {ch: [] for ch in chs}
        self.video[sid] = {ch: [] for ch in chs}
        self._dood[sid] = {ch: [] for ch in chs}
        self.parts[sid] = {}
        self._meld(sid)
        self._delen[sid], self._plek[sid], self._spoed[sid], self._bij[sid] = [], {}, set(), asyncio.Event()
        self._tasks[sid] = self.coord.entry.async_create_background_task(self.hass, self._prepare(s), f"{DOMAIN} dossier {sid}")

    async def restart_prep(self, sid: str) -> None:
        s = self.get(sid)
        if self.is_open(s):
            await self._stop_prep(sid)
            self._start_prep(s)

    async def _stop_prep(self, sid: str) -> None:
        taken = [t for t in (self._tasks.pop(sid, None), *self._spoed.pop(sid, ())) if t and not t.done()]
        for t in taken:
            t.cancel()
        await asyncio.gather(*taken, return_exceptions=True)

    def _vergeet(self, sid: str) -> None:
        self._meld(sid)                      # wie nog op beeld wacht, hoort het meteen
        for d in (self.frames, self.video, self.parts, self.prep, self._dood, self._delen, self._plek, self._bij):
            d.pop(sid, None)

    @callback
    def pressure(self, prio: int = 0) -> None:
        """Iemand met meer voorrang wacht en alle plaatsen zijn bezet: het laatst gestarte deel stopt en komt later terug."""
        nu = time.monotonic()
        # een deel zonder proc start net en heeft al een plaats, behalve bij een kijker: die kan zelf nog wachten
        lopend = [d for sid, ds in self._delen.items() for d in ds if not d.weg
                  and (d.proc.returncode is None if d.proc else not d.spoed)
                  and (prio < 1 or not d.spoed or nu - self._plek[sid].get(d.spoed, (0, 0, 0))[2] > STIL_S)]
        if lopend:
            max(lopend, key=lambda d: (not d.spoed, d.sinds)).stop()

    # ---------- wat is er, wat ontbreekt ----------
    def progress(self, sid: str) -> dict:
        p = self.prep.get(sid) or {}
        dood = sum(b - a for x in self._dood.get(sid, {}).values() for a, b in x) // 1000
        klaar = sum(d for x in self.video.get(sid, {}).values() for _, d in x) // 1000
        total = p.get("total", 0)
        return {"state": p.get("state", "gesloten"), "total": total,
                "done": total if p.get("state") == "klaar" else min(total, klaar + dood),
                "failed": p.get("failed", 0), "error": p.get("error"),
                "zonder": [] if p.get("state", "bezig") == "bezig" else [ch for ch, x in self.video.get(sid, {}).items() if not x],
                "photos": sum(len(x) for x in self.frames.get(sid, {}).values())}

    def _gaten(self, sid: str, ch: int) -> list[tuple[int, int]]:
        """Opgenomen, nog niet binnen en nog niet bezig, in ms."""
        bezet = [(a, a + d) for a, d in self.video[sid][ch]] + self._dood[sid][ch]
        bezet += [(d.a * 1000, d.b * 1000) for d in self._delen[sid] if d.ch == ch and d.b > d.a]   # geen losse foto's
        return aftrekken([(a * 1000, b * 1000) for a, b in self.parts[sid].get(ch, [])], bezet, HOLE_S * 1000)

    def _kies(self, s: dict) -> Deel | None:
        """Het volgende deel: eerst wat een kijker zo meteen nodig heeft, dan rond de vermoedelijke tijdstippen."""
        sid, nu = s["id"], time.monotonic()
        kijkt = [(ch, ts) for ch, ts, t in self._plek[sid].values() if nu - t < 600]
        hints = [h for h in [s["hint"], *(v.get("hint") for v in s["viewers"])] if h]
        best = None
        for ch in self.video[sid]:
            for a, b in self._gaten(sid, ch):
                a, b = -(-a // 1000), b // 1000
                if b - a < 1:
                    continue
                keuzes = [(9e9 + a, a)]
                for h in hints:
                    keuzes.append((1e6 + (0 if a <= h < b else min(abs(a - h), abs(b - h))), max(a, h - 30) if a <= h < b else a))
                for c, ts in kijkt:
                    if a <= ts < b:
                        keuzes.append(((c != ch) * 1000, ts if c == ch else a))
                    else:      # vooruit is dringender dan achteruit
                        keuzes.append(((c != ch) * 1000 + (a - ts if a > ts else 600 + ts - b), a))
                score, van = min(keuzes)
                if best is None or score < best[0]:
                    best = (score, ch, van, min(b, van + PIECE_S))
        return Deel(*best[1:]) if best else None

    # ---------- klaarzetten ----------
    async def _zoek_delen(self, s: dict) -> None:
        tz = dt_util.get_default_time_zone()
        d, last = datetime.fromtimestamp(s["start"], tz).date(), datetime.fromtimestamp(s["end"], tz).date()
        days = []
        while d <= last:
            days.append(d.strftime("%Y%m%d"))
            d += timedelta(days=1)
        out = {}
        for c in s["channels"]:
            parts = []
            for day in days:
                for seg in await self.coord.client.record_search(c["channel"], day):
                    parts += seg["parts"]
            # een stuk over middernacht kan bij beide dagen staan
            out[c["channel"]] = [[a, b] for a, b in samen([(max(a, s["start"]), min(b, s["end"])) for a, b in parts
                                                           if min(b, s["end"]) - max(a, s["start"]) >= 1], 0)]
        self.parts[s["id"]] = out

    def _bestaand(self, sid: str, chs: list[int]) -> dict[int, tuple[list[int], list[tuple[int, int]]]]:
        """Wat er na een herstart van HA nog op de schijf staat."""
        out = {}
        for ch in chs:
            d = self.folder / sid / str(ch)
            d.mkdir(parents=True, exist_ok=True)
            fotos, stukken = [], []
            for f in d.iterdir():
                if f.is_dir() or f.name.endswith(".tmp.jpg") or f.suffix == ".ok":
                    shutil.rmtree(f, True) if f.is_dir() else f.unlink(missing_ok=True)
                elif f.suffix == ".jpg" and f.stem.isdigit():
                    fotos.append(int(f.stem))
                elif f.suffix == ".mp4":
                    a, _, n = f.stem[1:].partition("_")
                    stukken.append((int(a), int(n)))
            out[ch] = (sorted(fotos), sorted(stukken))
        return out

    async def _prepare(self, s: dict) -> None:
        sid, p = s["id"], self.prep[s["id"]]
        try:
            for ch, (fotos, stukken) in (await self.hass.async_add_executor_job(self._bestaand, sid, list(self.video[sid]))).items():
                self.frames[sid][ch], self.video[sid][ch] = fotos, stukken
            for poging in range(6):
                try:
                    await self.coord.client.ensure_clock()
                    await self._zoek_delen(s)
                    break
                except VigiError as e:
                    if poging == 5:
                        raise
                    p["error"] = f"recorder antwoordt niet ({e}), opnieuw proberen"
                    await asyncio.sleep(10 * (poging + 1))
            p["error"] = None
            p["total"] = sum(b - a for x in self.parts[sid].values() for a, b in x)
            self._meld(sid)
            if not p["total"]:
                p.update(state="fout", error="Geen opnames in dit venster.")
                return
            over = self._overview(s)
            workers = [asyncio.ensure_future(self._worker(s, p, over)) for _ in range(WORKERS)]
            try:
                await asyncio.gather(*workers)
            finally:
                for w in workers:
                    w.cancel()
                await asyncio.gather(*workers, return_exceptions=True)
            if not any(self.video[sid].values()):
                p.update(state="fout", error=p["error"] or "Er konden geen beelden opgehaald worden.")
            else:
                p["state"] = "klaar"
                if not s.get("ready"):
                    s["ready"] = int(time.time())
                    self._save()
                    self._notify(sid, "Een dossier met camerabeelden is klaar.")
                await self._klaargezet(s)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001  fout naar de kaart
            p.update(state="fout", error=_mask(str(e) or type(e).__name__)[:200])
            _LOGGER.warning("Dossier %s klaarzetten mislukt: %s", sid, _mask(str(e) or type(e).__name__)[:300], exc_info=_LOGGER.isEnabledFor(logging.DEBUG))

    @callback
    def _add_frames(self, sid: str, ch: int, ts: list[int]) -> None:
        have = self.frames.get(sid, {}).get(ch)
        if have is not None:
            for t in ts:
                if t not in have:
                    insort(have, t)

    def _overview(self, s: dict) -> list[tuple[int, int, int]]:
        """Plekken voor het overzicht (kanaal, tijdstip, einde van dat deel), de dringendste achteraan.

        Een replay openen duurt maar 0,3 s (gemeten 24/12/2026). Losse foto's over het hele venster geven dus na een
        minuut al een bruikbaar beeld bij het schuiven, het klaarzetten vult daarna aan."""
        left = [(ch, a // 1000, b // 1000) for ch in self.video[s["id"]] for a, b in self._gaten(s["id"], ch)]
        step = max(OVER_S, sum(b - a for _, a, b in left) // OVER_MAX)
        spots = [(ch, t, b) for ch, a, b in left for t in range(a, b - 2, step)]
        hints = [h for h in [s["hint"], *(v.get("hint") for v in s["viewers"])] if h]
        n = {x: i for i, x in enumerate(sorted(spots, key=lambda x: (x[0], x[1])))}
        near = {x: min((abs(x[1] - h) for h in hints), default=9e9) for x in spots}
        # eerst een minuut rond het vermoedelijke tijdstip, dan heel het venster grof en daarna fijner
        return sorted(spots, key=lambda x: (near[x] > 60, (n[x] % 4 != 0) + (n[x] % 2 != 0), near[x], x[1]), reverse=True)

    async def _grab(self, sid: str, ch: int, ts: int, end: int) -> bool:
        """Een enkele foto: replay openen, het eerste sleutelbeeld nemen en weer dicht."""
        d = self.folder / sid / str(ch)
        out, tmp = d / f"{ts}.jpg", d / f"{ts}.tmp.jpg"
        await self.coord.client.ensure_clock()
        if not await self.hass.async_add_executor_job(out.exists):
            deel = Deel(ch, ts, ts)
            deel.proc = proc = await asyncio.create_subprocess_exec(
                self.coord.clips._binary(), "-hide_banner", "-nostdin", "-y", "-skip_frame", "nokey",  # noqa: SLF001
                "-rtsp_transport", "tcp", "-timeout", "5000000", "-analyzeduration", "500000", "-probesize", "500000",
                "-i", self.coord.client.replay_url(ch, ts, min(end, ts + 10)), "-map", "0:v:0", "-frames:v", "1",
                "-vf", f"scale={WIDTH}:-2:flags=area", "-q:v", "5", "-f", "image2", "-update", "1", str(tmp),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            self._delen[sid].append(deel)
            try:
                await asyncio.wait_for(proc.wait(), 10)
            except asyncio.TimeoutError:
                pass
            finally:
                self._delen[sid].remove(deel)
                _stop(proc)
                await proc.wait()

            def _keep() -> bool:
                if proc.returncode == 0 and tmp.exists() and tmp.stat().st_size:
                    tmp.replace(out)
                    return True
                tmp.unlink(missing_ok=True)
                return False
            if not await self.hass.async_add_executor_job(_keep):
                return deel.weg          # plaats afgestaan is geen fout
        self._add_frames(sid, ch, [ts])
        return True

    async def _worker(self, s: dict, p: dict, over: list) -> None:
        sid, slots = s["id"], self.coord.clips._slots  # noqa: SLF001
        mis = 0
        while over and mis < 5:            # lukt het niet, dan gewoon verder met de volledige delen
            await slots.acquire(_Job())
            try:
                if over:
                    mis = 0 if await self._grab(sid, *over.pop()) else mis + 1
            finally:
                slots.release()
        while True:
            if await self.hass.async_add_executor_job(self._size_left) <= 0:
                raise ValueError("te weinig vrije schijfruimte op Home Assistant")
            if not self._kies(s):
                if not self._delen[sid]:
                    return
                await self._wacht(sid, 5)      # een lopend deel kan nog mislukken of zijn plaats afstaan
                continue
            await slots.acquire(_Job())
            deel = None
            try:
                deel = self._kies(s)
                if deel:
                    pauze = await self._haal(s, p, deel)
            finally:
                slots.release()
            if deel and pauze:
                await asyncio.sleep(pauze)

    async def _wacht(self, sid: str, sec: float) -> None:
        """Wachten tot er iets bijkomt in dit dossier."""
        ev = self._bij.get(sid)
        if ev:
            try:
                await asyncio.wait_for(ev.wait(), sec)
            except asyncio.TimeoutError:
                pass

    @callback
    def _meld(self, sid: str) -> None:
        ev = self._bij.get(sid)
        if ev:
            self._bij[sid] = asyncio.Event()
            ev.set()

    def usage(self) -> tuple[int, int]:
        """Vrij op de schijf en echt ingenomen door alle dossiers samen (ook tijdelijke bestanden), in bytes."""
        self.folder.mkdir(parents=True, exist_ok=True)
        used = 0
        for root, _dirs, files in os.walk(self.folder):
            for f in files:
                try:
                    used += os.stat(os.path.join(root, f)).st_size
                except OSError:      # intussen verplaatst of gewist
                    pass
        return shutil.disk_usage(self.folder).free, used

    def _size_left(self) -> int:
        try:
            free, used = self.usage()
        except OSError:
            return 0
        return min(free - MIN_FREE, MAX_BYTES - used)

    async def _haal(self, s: dict, p: dict, deel: Deel) -> float:
        """Een deel ophalen; de slot is al genomen. Geeft hoelang te wachten voor het volgende."""
        sid = s["id"]
        self._delen[sid].append(deel)
        rc, err = 1, ""
        try:
            rc, err = await self._stroom(sid, deel)
        finally:
            self._delen[sid].remove(deel)
            self._meld(sid)
        if deel.weg:
            return 0 if deel.spoed else 2
        rest = deel.b - deel.pos / 1000
        if rest < HOLE_S:
            return 0
        # ffmpeg eindigt ook zonder foutcode als de recorder halverwege stopt: dat mag geen stil gat worden
        van, blok = deel.pos // 1000, (deel.ch, deel.pos // 60_000)
        n = p["tries"][blok] = p["tries"].get(blok, 0) + 1
        staart = rc == 0 and rest <= TAIL_S and any(deel.b == b for _, b in self.parts[sid].get(deel.ch, []))
        _LOGGER.debug("Dossier %s kanaal %s vanaf %s poging %s: %s", sid, deel.ch, van, n, err[-300:])
        if n < (2 if staart else 10 if _BUSY_RE.search(err) else 4):
            return min(30, 3 * n)
        tot = min(deel.b, van + (TAIL_S if staart else 60))
        self._dood[sid][deel.ch].append((van * 1000, tot * 1000))
        if not staart:
            p["failed"] += tot - van
            p["error"] = f"{p['failed']} seconden beeld konden niet opgehaald worden"
        return 0

    async def _stroom(self, sid: str, deel: Deel) -> tuple[int, str]:
        """Replay kopieren in stukjes, met daarnaast een foto per sleutelbeeld. Elk stukje is meteen te bekijken."""
        d, van, tot = self.folder / sid / str(deel.ch), deel.a * 1000, deel.b
        work = d / f"{deel.a}_{id(deel):x}.tmp"
        await self.hass.async_add_executor_job(lambda: work.mkdir(parents=True))
        eerste: list[int] = []

        def _fotos() -> list[int]:
            """Foto's die af zijn op hun plaats zetten; de laatste wordt misschien nog geschreven."""
            ts = []
            for ms in sorted(int(f.stem) for f in work.glob("*.jpg")):
                f, t = work / f"{ms}.jpg", (van + ms) // 1000
                if f.read_bytes().endswith(b"\xff\xd9"):
                    f.replace(d / f"{t}.jpg")
                    ts.append(t)
            return ts

        def _stukje(naam: str, a: int, n: int) -> bool:
            f = work / naam
            if n < 40 or not f.is_file() or not f.stat().st_size:
                return False
            f.replace(d / f"v{a}_{n}.mp4")
            return True
        proc = None
        try:
            await self.coord.client.ensure_clock()
            duur = str(deel.b - deel.a)
            deel.proc = proc = await asyncio.create_subprocess_exec(
                self.coord.clips._binary(), "-hide_banner", "-nostdin", "-y", "-nostats", "-loglevel", "error",  # noqa: SLF001
                "-skip_frame", "nokey", "-rtsp_transport", "tcp", "-timeout", "15000000",
                "-analyzeduration", "1000000", "-probesize", "1000000",
                "-i", self.coord.client.replay_url(deel.ch, deel.a, deel.b),
                "-map", "0:v:0", "-t", duur, "-c", "copy", "-f", "segment", "-segment_time", "1.5", "-reset_timestamps", "1",
                "-segment_format", "mp4", "-segment_format_options", "movflags=+frag_keyframe+empty_moov+default_base_moof",
                "-segment_list", "pipe:1", "-segment_list_type", "csv", str(work / "%06d.mp4"),
                "-map", "0:v:0", "-t", duur,
                "-vf", f"setpts=PTS-STARTPTS,select='isnan(prev_selected_t)+gte(t-prev_selected_t,{STEP_S})',"
                       f"scale={WIDTH}:-2:flags=area,settb=1/1000",
                "-fps_mode", "passthrough", "-enc_time_base", "1/1000", "-q:v", "5", "-frame_pts", "1", "-f", "image2",
                str(work / "%d.jpg"), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            if deel.weg:
                _stop(proc)
            fout = asyncio.ensure_future(proc.stderr.read())
            t0 = time.monotonic()
            try:
                while line := await asyncio.wait_for(proc.stdout.readline(), 30):
                    naam, a, b = line.decode().strip().rsplit(",", 2)
                    if not eerste:
                        eerste.append(round(float(a) * 1000))
                    a, b = van + round(float(a) * 1000) - eerste[0], van + round(float(b) * 1000) - eerste[0]
                    if await self.hass.async_add_executor_job(_stukje, naam, a, b - a):
                        if sid not in self.video:
                            break
                        # een deel dat iets eerder begint dan gevraagd mag geen dubbels geven
                        if (a, b - a) not in self.video[sid][deel.ch]:
                            insort(self.video[sid][deel.ch], (a, b - a))
                        deel.pos = max(deel.pos, b)
                        self._meld(sid)
                    self._add_frames(sid, deel.ch, await self.hass.async_add_executor_job(_fotos))
                    # ver genoeg: een ander deel is hier verder begonnen, of de recorder stopt niet vanzelf
                    if deel.pos >= deel.b * 1000 or time.monotonic() - t0 > duur_max(deel):
                        if deel.b < tot or deel.pos < deel.b * 1000:
                            _stop(proc)      # anders eindigt ffmpeg zelf, met de laatste foto erbij
                        break
                await asyncio.wait_for(proc.wait(), 5)
                klaar = deel.pos >= deel.b * 1000 - HOLE_S * 1000
                return (0 if klaar else proc.returncode), _mask((await fout).decode(errors="replace"))
            except asyncio.TimeoutError:
                return 1, "timed out"
            finally:
                fout.cancel()
        finally:
            if proc:
                _stop(proc)
                await proc.wait()
            if sid in self.frames and proc and not deel.weg:
                self._add_frames(sid, deel.ch, await self.hass.async_add_executor_job(_fotos))
            await self.hass.async_add_executor_job(shutil.rmtree, str(work), True)

    # ---------- een kijker vraagt beeld ----------
    def _zoek(self, sid: str, ch: int, ms: int) -> int:
        """Plaats in de lijst van het stukje met dit tijdstip, of -1."""
        lijst = self.video[sid][ch]
        i = bisect_right(lijst, (ms, 9e9)) - 1
        for k in (i, i - 1):
            if k >= 0 and lijst[k][0] <= ms < sum(lijst[k]):
                return k
        # een gaatje tussen twee delen
        return i + 1 if i + 1 < len(lijst) and lijst[i + 1][0] - ms < HOLE_S * 1000 and not self._gat_op(sid, ch, ms) else -1

    def _gat_op(self, sid: str, ch: int, ms: int) -> bool:
        return any(a <= ms < b for a, b in self._gaten(sid, ch)) or any(d.ch == ch and d.pos <= ms < d.b * 1000 for d in self._delen[sid])

    async def stukken(self, s: dict, wie: str, ch: int, ms: int, n: int) -> dict:
        """Aansluitende stukjes vanaf dit tijdstip. Staan ze er nog niet, dan begint meteen een replay op die plaats.

        Antwoord: {"stukken": [(begin, duur)]}, {"geen": volgend tijdstip met beeld of None} of {"wacht": True}."""
        sid = s["id"]
        if ch not in self.video.get(sid, {}):
            return {"geen": None}
        self._plek[sid][wie] = (ch, ms // 1000, time.monotonic())
        einde = time.monotonic() + WAIT_S
        while sid in self.video:
            i = self._zoek(sid, ch, ms)
            if i >= 0:
                lijst = self.video[sid][ch]
                uit = [lijst[i]]
                for x in lijst[i + 1:]:
                    if len(uit) >= n or x[0] - sum(uit[-1]) > 300:
                        break
                    if x[0] + x[1] > sum(uit[-1]):
                        uit.append(x)
                return {"stukken": uit}
            if self.parts[sid] or self.prep[sid]["state"] != "bezig":
                if not self._gat_op(sid, ch, ms):
                    # hier is geen opname (of ze lukt niet): waar begint de volgende?
                    dood = self._dood[sid][ch]
                    volg = [max(a, ms) for a, b in aftrekken([(a * 1000, b * 1000) for a, b in self.parts[sid].get(ch, [])], dood, HOLE_S * 1000) if b > ms + 1000]
                    volg = [v for v in volg if v > ms + 500]
                    return {"geen": min(volg) if volg else None}
                self._begin_spoed(s, wie, ch, ms)
            if time.monotonic() > einde:
                return {"wacht": True}
            await self._wacht(sid, max(.1, einde - time.monotonic()))
        return {"geen": None}

    @callback
    def _begin_spoed(self, s: dict, wie: str, ch: int, ms: int) -> None:
        sid = s["id"]
        if sid not in self._spoed:           # het dossier stopt of begint net opnieuw
            return
        for d in self._delen[sid]:
            if d.ch == ch and not d.weg and d.a * 1000 <= ms < d.b * 1000 and (ms - d.pos < NEAR_S * 1000):
                return                                                  # komt er zo aan
        for d in self._delen[sid]:                                      # deze kijker keek ergens anders
            if d.spoed == wie and not any(w != wie and c == d.ch and d.a <= t < d.b for w, (c, t, _) in self._plek[sid].items()):
                d.stop()
        for d in self._delen[sid]:                                      # een deel dat hier later zou komen stopt voor deze plaats
            if d.ch == ch and not d.weg and d.a * 1000 < ms < d.b * 1000:
                d.b = max(d.a + 1, ms // 1000)
        a = ms // 1000
        gat = next((g for g in self._gaten(sid, ch) if g[0] <= ms < g[1]), None)
        if not gat:
            return
        deel = Deel(ch, max(a, -(-gat[0] // 1000)), min(gat[1] // 1000, a + PIECE_S), wie)
        if deel.b - deel.a < 1:
            return
        self._delen[sid].append(deel)            # meteen: niemand anders begint hier nog
        t = self.coord.entry.async_create_background_task(self.hass, self._doe_spoed(s, deel), f"{DOMAIN} spoed {sid}")
        self._spoed[sid].add(t)
        t.add_done_callback(lambda x: self._spoed.get(sid, set()).discard(x))

    async def _doe_spoed(self, s: dict, deel: Deel) -> None:
        sid, slots = s["id"], self.coord.clips._slots  # noqa: SLF001
        pauze = 0.0
        try:
            await slots.acquire(_Spoed())
            try:
                if deel.weg or await self.hass.async_add_executor_job(self._size_left) <= 0:
                    return
                self._delen[sid].remove(deel)
                pauze = await self._haal(s, self.prep[sid], deel)
            finally:
                slots.release()
            if pauze and not deel.weg:
                await asyncio.sleep(min(pauze, 2))
        except VigiError as e:
            _LOGGER.debug("Beeld voor een kijker: %s", e)
        finally:
            if deel in self._delen.get(sid, []):
                self._delen[sid].remove(deel)
            self._meld(sid)

    def lees(self, sid: str, ch: int, stukken: list[tuple[int, int]]) -> list[bytes]:
        d = self.folder / sid / str(ch)
        # Safari speelt H.265 enkel met de naam hvc1; de instellingen staan in de kop, dus dat mag
        return [(d / f"v{a}_{n}.mp4").read_bytes().replace(b"hev1", b"hvc1", 1) for a, n in stukken]


def duur_max(deel: Deel) -> float:
    return deel.b - deel.a + 60


__all__ = ["Deel", "Ophalen", "aftrekken", "samen"]
