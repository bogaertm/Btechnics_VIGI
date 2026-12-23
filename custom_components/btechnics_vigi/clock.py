"""Klok van de recorder: welk uur moet er in een replay-URL staan? (melding Matthias 23/12/2026)

Het API-document schrijft starttime met een z (UTC) voor, maar de recorder van Trefpunt leest dat uur als zijn eigen
lokale tijd. Tot en met 0.9.2 kwam in de winter dus overal beeld van een uur te vroeg terug. De lijst met opnames
(epoch) klopt wel, gemeten op alle vijf kanalen.

Daarom wordt niets meer aangenomen. Van het laatste opgenomen stuk (einde E volgens de lijst) vragen we een plek vlak
voor E op, en dezelfde plek een uur later. Enkel als de eerste beeld geeft (PLAY 200) en de tweede niet (454, daar is
nog niets opgenomen) klopt de omzetting. Zo valt ook zomertijd of een andere instelling op de recorder op.
Zonder geslaagde controle geeft client.replay_url geen enkel adres: geen beeld is beter dan beeld met een fout uur.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.util import dt as dt_util

from .api import VigiClient, VigiError, utc_stamp
from .probe import rtsp_play

_LOGGER = logging.getLogger(__name__)
VALID_S = 3600            # zo lang blijft een geslaagde controle gelden
KEEP_S = 24 * 3600        # zo lang mag de vorige blijven gelden als de recorder even bezet is
BEFORE_S = 30             # zoveel voor het einde van het laatste stuk
AHEAD_S = 120             # opnames verder in de toekomst: de klok van de recorder loopt voor
LEEG = 454                # antwoord op PLAY als er op dat uur geen opname is
WRONG = ("Het uur van de recorder klopt niet met dat van Home Assistant. Er worden geen opnames getoond, "
         "want het uur bij de beelden zou fout zijn. Kijk de datum, het uur en de tijdzone van de recorder na.")
UNSURE = "Het uur van de recorder kon nog niet gecontroleerd worden. Probeer over een minuut opnieuw."


class ClockWrong(VigiError):
    """Zeker fout, niet zomaar onbereikbaar."""


def _offset(ts: float) -> int:
    """Seconden verschil met UTC in de tijdzone van Home Assistant op dat moment."""
    return int(datetime.fromtimestamp(ts, dt_util.get_default_time_zone()).utcoffset().total_seconds())


def _standard(ts: float) -> int:
    """Idem, zonder zomeruur."""
    d = datetime.fromtimestamp(ts, dt_util.get_default_time_zone())
    return int((d.utcoffset() - (d.dst() or timedelta(0))).total_seconds())


MODES: dict[str, Callable[[float], int]] = {"lokaal": _offset, "standaard": _standard, "utc": lambda _ts: 0}


class ReplayClock:
    def __init__(self, client: VigiClient, channels: Callable[[], list[int]], on_change=lambda _wrong: None) -> None:
        self.client = client
        self._channels = channels
        self._on_change = on_change
        self.mode: str | None = None
        self.checked = 0.0
        self.error: str | None = None
        self._off: int | None = None
        self._lock = asyncio.Lock()

    def shift(self, ts: float) -> int:
        """Seconden die bij de epoch moeten om het uur te krijgen dat de recorder verwacht."""
        if self.mode is None:
            raise VigiError(self.error or UNSURE)
        return MODES[self.mode](ts)

    def unsure(self, start: float, end: float) -> bool:
        """Ligt er een wissel van zomer- of winteruur tussen dit venster en nu? De meting zegt enkel iets over nu."""
        now = _offset(time.time())
        return self.mode == "lokaal" and any(_offset(t) != now for t in (start, end))

    def status(self) -> dict:
        return {"mode": self.mode, "checked": self.checked, "error": self.error}

    async def ensure(self) -> None:
        """Controle als ze te oud is; VigiError als het uur fout is of nooit gecontroleerd raakte."""
        async with self._lock:
            now, off = time.time(), _offset(time.time())
            if off != self._off:          # wissel van zomer- of winteruur: de vorige meting telt niet meer
                self.mode = None
            if self.mode and now - self.checked < VALID_S:
                return
            try:
                mode = await self._measure()
            except ClockWrong as e:
                self.mode, self.error = None, str(e)
                self._on_change(self.error)
                raise
            except VigiError as e:
                if self.mode and now - self.checked < KEEP_S:
                    _LOGGER.debug("Uur van de recorder nu niet te controleren (%s), vorige controle blijft gelden", e)
                    return
                self.mode, self.error = None, UNSURE
                raise VigiError(UNSURE) from e
            if mode != self.mode:
                _LOGGER.info("Uur van de recorder gecontroleerd: replay in %s tijd", mode)
            self.mode, self.checked, self._off, self.error = mode, time.time(), off, None
            self._on_change(None)

    async def _last(self) -> tuple[int, int, int]:
        """(kanaal, begin, einde) van het stuk dat het laatst opgenomen is."""
        now = time.time()
        best = None
        for back in (0, 86400):
            day = datetime.fromtimestamp(now - back, dt_util.get_default_time_zone()).strftime("%Y%m%d")
            for ch in self._channels():
                try:
                    segs = await self.client.record_search(ch, day)
                except VigiError as e:
                    _LOGGER.debug("Uur controleren, kanaal %s: %s", ch, e)
                    continue
                for a, b in (p for s in segs for p in s["parts"]):
                    if best is None or b > best[2]:
                        best = (ch, a, b)
            if best:
                return best
        raise VigiError("geen recente opname om het uur mee te controleren")

    async def _measure(self) -> str:
        ch, a, b = await self._last()
        if b > time.time() + AHEAD_S:
            raise ClockWrong(WRONG)
        at = max(a + 1, b - BEFORE_S)

        async def beeld(extra: int) -> bool:
            st = await rtsp_play(self.client.raw_replay_url(ch, utc_stamp(at + extra), utc_stamp(at + extra + 60)),
                                 self.client.username, self.client.password_for_diagnose())
            if st not in (200, LEEG):
                raise VigiError(f"recorder antwoordt {st} bij het controleren van het uur")
            return st == 200

        tried = set()
        iets = False
        for mode, f in MODES.items():
            off = f(at)
            if off in tried:
                continue
            tried.add(off)
            # Bezet kan er ook uitzien als leeg: daarom na de lege plek nog eens de plek met beeld.
            if await beeld(off):
                iets = True
                if not await beeld(off + 3600) and await beeld(off):
                    return mode
        if not iets:         # nergens beeld kan ook een recorder zijn die even niets geeft: dat bewijst niets
            for uur in (-1, -2, 2, 3):
                if await beeld(uur * 3600):
                    break
            else:
                raise VigiError("recorder geeft nu geen enkel beeld")
        raise ClockWrong(WRONG)
