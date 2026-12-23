"""Snelle start van livebeeld en opnames: de stroom van de recorder ongewijzigd doorgeven als mp4 in stukjes.

Waarom (gemeten 24/12/2026, klacht Matthias "laden beelden is extreem traag"): HLS van HA geeft pas beeld als er een
stuk van 6 s klaar is (opnames: 8 s), en WebRTC lukt van buitenaf niet, zodat livebeeld eerst 8 s op niets wachtte.
Hier gaat elk stukje van een halve seconde meteen naar de browser (fetch en MediaSource in de kaart). Er wordt niets
omgezet: de Pi kopieert enkel. Een replay telt mee in de 4 plaatsen van de recorder (clips.py).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from aiohttp import web

from .clips import _NO_PARAMS_RE, _mask

_LOGGER = logging.getLogger(__name__)
MAX_REPLAY = 2
MAX_LIVE = 8
FIRST_S = 12        # zo lang wachten op het eerste beeld
IDLE_S = 20         # daarna: niets meer van de recorder
TRIES = 3


class Busy(Exception):
    """Alle plaatsen bezet."""


class FastStreams:
    def __init__(self, binary: Callable[[], str], on_free: Callable[[], None]) -> None:
        self._binary = binary
        self._on_free = on_free
        self._active: list[dict] = []

    @property
    def replays(self) -> int:
        return len([a for a in self._active if a["replay"]])

    async def _open(self, url: str, seconds: int | None) -> tuple[asyncio.subprocess.Process, bytes]:
        """Start ffmpeg en wacht op het begin van het bestand (tot het eerste beeld)."""
        err = b""
        for _ in range(TRIES):
            proc = await asyncio.create_subprocess_exec(
                self._binary(), "-hide_banner", "-nostdin", "-loglevel", "error", "-rtsp_transport", "tcp", "-timeout", "10000000",
                "-analyzeduration", "1000000", "-probesize", "1000000", "-i", url, "-map", "0:v:0", "-c", "copy",
                *(["-t", str(seconds)] if seconds else []), "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
                "-frag_duration", "500000", "-flush_packets", "1", "-f", "mp4", "pipe:1",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            head = b""
            try:
                async with asyncio.timeout(FIRST_S):
                    while b"moof" not in head:
                        chunk = await proc.stdout.read(65536)
                        if not chunk:
                            break
                        head += chunk
                if b"moof" in head:
                    # Safari speelt H.265 enkel met de naam hvc1; de instellingen staan in de kop, dus dat mag
                    i = head.index(b"moof")
                    return proc, head[:i].replace(b"hev1", b"hvc1") + head[i:]
                err = await proc.stderr.read()
            except TimeoutError:
                err = b"geen beeld op tijd"
            except BaseException:
                await self._kill(proc)
                raise
            await self._kill(proc)
            if not _NO_PARAMS_RE.search(err.decode(errors="replace")):
                break
        raise ConnectionError(_mask(err.decode(errors="replace"))[-200:])

    @staticmethod
    async def _kill(proc: asyncio.subprocess.Process) -> None:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        # de pijp leegmaken, anders kan wait() blijven hangen
        await proc.communicate()

    async def serve(self, request: web.Request, url: str, seconds: int | None, user: str, replay: bool) -> web.StreamResponse:
        for a in [a for a in self._active if replay and a["replay"] and a["user"] == user]:
            a["task"].cancel()                       # zelfde gebruiker kiest een ander moment
            self._active.remove(a)
        if len([a for a in self._active if a["replay"] == replay]) >= (MAX_REPLAY if replay else MAX_LIVE):
            raise Busy
        me = {"user": user, "replay": replay, "task": asyncio.current_task()}
        self._active.append(me)
        proc = None
        try:
            proc, head = await self._open(url, seconds)
            resp = web.StreamResponse(headers={"Content-Type": "video/mp4", "Cache-Control": "no-store", "X-Accel-Buffering": "no"})
            await resp.prepare(request)
            await resp.write(head)
            while True:
                async with asyncio.timeout(IDLE_S):
                    chunk = await proc.stdout.read(65536)
                if not chunk:
                    break
                async with asyncio.timeout(IDLE_S):  # kijker die niet meer leest
                    await resp.write(chunk)
            await resp.write_eof()
            return resp
        finally:
            if me in self._active:
                self._active.remove(me)
            if proc:
                await asyncio.shield(self._kill(proc))
            self._on_free()

    async def stop_all(self) -> None:
        for a in list(self._active):
            a["task"].cancel()
        self._active.clear()
