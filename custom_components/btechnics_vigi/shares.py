"""Dossiers: een tijdsvenster van een of meer camera's laten bekijken via een persoonlijke link (vraag Matthias 23/12/2026).

Opzet:
- de beheerder kiest camera's, venster en reden; hier worden er om de ca. 5 s foto's van gemaakt (enkel sleutelbeelden
  decoderen, dat is licht genoeg voor de Pi). De recorder speelt altijd op normale snelheid en kent max 4 replays:
  wie zelf opnames bekijkt krijgt voorrang (clips.py, _Slots), dan stopt hier een deel en begint later opnieuw;
- elke kijker heeft een eigen link (geheim deel na de #, komt dus in geen enkel serverlogboek) en een code.
  Link en code worden enkel als hash bewaard. Na de juiste code hangt de link vast aan dat toestel;
- de naam van de kijker wordt in elke foto gebrand. Een schermopname beletten kan niet, terugvinden wel.
Camerawet art. 9: enkel personen onder het gezag van de verantwoordelijke, met discretieplicht (bevestigen voor het
eerste beeld). Art. 6: beelden zonder bewijswaarde max. 1 maand, dus een venster gaat niet verder terug
dan 30 dagen en een dossier vervalt zodra het oudste beeld 30 dagen oud is.
De foto's staan op de schijf in .cache (niet in de back-ups) en gaan weg bij stoppen of vervallen.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import re
import secrets
import shutil
import time
from bisect import insort
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import VigiError
from .clips import _BUSY_RE, _mask, split_pieces
from .const import DOMAIN, MAX_AGE_S, TOO_OLD
from .messages import MessageError, Messenger

_LOGGER = logging.getLogger(__name__)
STEP_S = 1.8                       # minstens zoveel tussen twee foto's: elk sleutelbeeld (om de 2 s bij deze camera's)
LONG_STEP_S = 4.5                  # voor grote dossiers en dossiers van voor 0.10.0: een foto om de 6 s
FRAG_S = 20                        # vloeiend fragment rond een moment
FRAG_FPS = 5
MAX_FRAGS = 40                     # per dossier, elk ongeveer 13 MB
WIDTH = 1280
PIECE_S = 120
WORKERS = 3
MAX_WINDOW_S = 12 * 3600
MAX_CAMERA_S = 24 * 3600           # venster maal aantal camera's
MAX_BYTES = 3_000_000_000          # alle dossiers samen
MIN_FREE = 5_000_000_000           # zoveel blijft er altijd vrij op de schijf van Home Assistant
PHOTO_BYTES = 150_000              # ruime schatting per foto, om vooraf te weigeren
OVER_S = 20                        # overzicht vooraf: een foto om de zoveel tijd, elk met een eigen korte replay (ca. 1 s)
OVER_MAX = 300                     # niet meer dan dit, anders duurt het overzicht langer dan het nut heeft
STRIP = 30                         # kleine foto's per strook voor de kijkpagina
STRIP_W, STRIP_H, STRIP_COLS = 256, 144, 6
GAP_S = 20                         # stopt een deel zoveel te vroeg, dan is de stroom onderbroken: opnieuw ophalen
KEEP_CLOSED_S = 90 * 86400         # verslag (wie keek, aanduidingen) na het sluiten, zonder beelden
MAX_VIEWERS = 25
REGISTER_S = 365 * 86400           # register van raadplegingen, ook als het dossier zelf al weg is
REGISTER_MAX = 20_000
VIEW_GAP_S = 30 * 60               # dezelfde persoon in hetzelfde dossier: binnen een half uur een regel
MAX_MOMENTS = 100                  # per kijker
TRIES = 5                          # foute codes na elkaar, dan 15 min wachten
LOCK_S = 15 * 60
CODE_S = 10 * 60                   # code via WhatsApp: zo lang geldig
CODE_WAIT_S = 60                   # tussen twee aanvragen
MAX_CODES = 6                      # aanvragen per link
TRIES_TOTAL = 15                   # daarna enkel nog met een nieuwe link
INTRO = "We vragen je hulp bij het bekijken van camerabeelden."
_NAME_RE = re.compile(r"[\x00-\x1f<>]")


class ShareError(Exception):
    """Fout met een boodschap voor de gebruiker."""


def _h(txt: str) -> str:
    return hashlib.sha256(txt.encode()).hexdigest()


def _code_h(code: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(salt), 60_000).hex()


def _clean(txt, n: int) -> str:
    return _NAME_RE.sub(" ", str(txt or "")).strip()[:n]


@lru_cache(maxsize=8)
def _overlay(size: tuple[int, int], text: str):
    """Doorzichtige laag, schuin over het hele beeld: naam en uur, daaronder klein "vertrouwelijk" en het kijkersnummer."""
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415
    w, h = size
    main, _, sub = text.partition("\n")
    font, klein = ImageFont.load_default(max(16, w // 42)), ImageFont.load_default(max(12, w // 64))
    side = int((w * w + h * h) ** 0.5) + 40
    lay = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    tw = int(d.textlength(main, font=font)) + w // 14
    dy = max(70, h // 5)
    for row, y in enumerate(range(0, side, dy)):
        for x in range(-(row % 2) * tw // 2, side, tw):
            d.text((x, y), main, font=font, fill=(255, 255, 255, 88), stroke_width=1, stroke_fill=(0, 0, 0, 88))
            d.text((x, y + int(font.size * 1.25)), sub, font=klein, fill=(255, 255, 255, 88), stroke_width=1, stroke_fill=(0, 0, 0, 88))
    lay = lay.rotate(24, resample=Image.Resampling.BILINEAR)
    a, b = (side - w) // 2, (side - h) // 2
    return lay.crop((a, b, a + w, b + h))


def watermark(path: Path, text: str, shot: str) -> bytes:
    """Naam en kijkuur schuin over het beeld, het uur van de opname zelf in een balkje linksonder."""
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415
    with Image.open(path) as im:
        im = im.convert("RGB")
    lay = _overlay(im.size, text)
    im.paste(lay, (0, 0), lay)
    font, d = ImageFont.load_default(max(16, im.width // 48)), ImageDraw.Draw(im)
    x0, y0, x1, y1 = d.textbbox((10, 0), shot, font=font)
    top = im.height - (y1 - y0) - 14
    d.rectangle((0, top, x1 + 10, im.height), fill=(0, 0, 0))
    d.text((10, top + 7 - y0), shot, font=font, fill=(255, 255, 255))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=75)
    return out.getvalue()


def strip(paths: list[Path], text: str) -> bytes:
    """Kleine foto's in een beeld, elk met de naam van de kijker: zo beweegt het beeld meteen mee bij het schuiven."""
    from PIL import Image  # noqa: PLC0415
    out = Image.new("RGB", (STRIP_W * STRIP_COLS, STRIP_H * -(-len(paths) // STRIP_COLS)))
    lay = _overlay((STRIP_W, STRIP_H), text)
    for i, p in enumerate(paths):
        with Image.open(p) as im:
            im.draft("RGB", (STRIP_W, STRIP_H))      # meteen verkleind decoderen, veel lichter voor de Pi
            im = im.convert("RGB").resize((STRIP_W, STRIP_H))
        im.paste(lay, (0, 0), lay)
        out.paste(im, (i % STRIP_COLS * STRIP_W, i // STRIP_COLS * STRIP_H))
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=65)
    return buf.getvalue()


class _FragJob:
    """Een kijker wacht op een fragment: voor de dossiers, na wie zelf een opname bekijkt."""
    prio = 1


class _Job:
    """Plaats op de recorder vragen met de laagste voorrang (na bekijken en vooraf ophalen)."""
    prio = 2


def _gb(n: float) -> str:
    return f"{n / 1e9:.1f}".replace(".", ",")


class ShareManager:
    def __init__(self, hass: HomeAssistant, coord, folder: Path) -> None:
        self.hass = hass
        self.coord = coord
        self.folder = folder
        self.shares: dict[str, dict] = {}
        self.frames: dict[str, dict[int, list[int]]] = {}
        self.prep: dict[str, dict] = {}          # voortgang: total, done, failed, state, error
        self._tasks: dict[str, asyncio.Task] = {}
        self._running: list[tuple[float, asyncio.subprocess.Process, dict]] = []
        self.messenger = Messenger(hass, coord.entry.entry_id)
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{coord.entry.entry_id}.dossiers", private=True)
        self._bad: dict[str, list[float]] = {}
        # apart bestand: een dossier verwijderen mag het register niet wissen
        self._reg_store: Store = Store(hass, 1, f"{DOMAIN}.{coord.entry.entry_id}.register", private=True)
        self.register: list[dict] = []
        self._viewed: dict[tuple[str, str], tuple[float, dict]] = {}
        self.frags: dict[str, dict[str, dict]] = {}          # {dossier: {sleutel: fragment}}
        self._frag_lock = asyncio.Lock()                    # een fragment tegelijk: elk beeld moet gedecodeerd worden
        self._unsub = None
        self._loaded = False

    # ---------- opslag ----------
    async def async_load(self) -> None:
        self.shares = (await self._store.async_load() or {}).get("shares", {})
        await self.messenger.async_load()
        self.register = (await self._reg_store.async_load() or {}).get("register", [])
        for s in self.open_shares():   # dossiers van voor 0.9.2
            s["expires"] = min(s["expires"], s["start"] + MAX_AGE_S)
        # Tot en met 0.9.2 toonden de foto's een ander uur dan erbij stond (clock.py): weg ermee, ze worden opnieuw gehaald
        for s in self.shares.values():
            if not s.get("clock"):
                await self.hass.async_add_executor_job(shutil.rmtree, str(self.folder / s["id"]), True)
        self._loaded = True
        await self._tick()
        for s in self.open_shares():
            if s.get("clock") and s["id"] not in self._tasks:
                self._start_prep(s)
        self._unsub = async_track_time_interval(self.hass, self._tick, timedelta(minutes=1))

    async def stop_all(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        for sid in list(self._tasks):
            await self._stop_prep(sid)
        for sid in list(self.frags):
            await self._stop_frags(sid)
        if self._loaded:      # nooit een lege lijst over de bewaarde dossiers schrijven
            await self._store.async_save(self._data())
            await self._reg_store.async_save(self._reg_data())

    @callback
    def _data(self) -> dict:
        return {"shares": self.shares}

    @callback
    def _reg_data(self) -> dict:
        return {"register": self.register}

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self._data, 5)

    def open_shares(self) -> list[dict]:
        return [s for s in self.shares.values() if self.is_open(s)]

    @staticmethod
    def is_open(s: dict) -> bool:
        return s["state"] == "open" and time.time() < s["expires"]

    async def _fix_old(self) -> None:
        """Dossiers van voor 0.9.3 rechtzetten zodra het uur van de recorder gekend is."""
        old = [s for s in self.shares.values() if not s.get("clock")]
        if not old:
            return
        try:
            await self.coord.client.ensure_clock()
        except VigiError as e:
            _LOGGER.debug("Oudere dossiers wachten op de controle van het uur: %s", e)
            return
        shift = self.coord.clock.shift
        for s in old:
            s["clock"] = 1
            for m in s["moments"]:       # aangeduid op een foto die zoveel te vroeg was
                if shift(m["ts"]):
                    m["ts"] -= shift(m["ts"])
                    m["fixed"] = True
            s["unsure"] = self.coord.clock.unsure(s["start"], s["end"])
            if self.is_open(s):
                s.pop("ready", None)
                for v in s["viewers"]:
                    v["seen"] = {}
                self.note("automatisch", "uur rechtgezet, foto's opnieuw opgehaald", s)
                self._start_prep(s)
        await self._store.async_save(self._data())

    async def _tick(self, _now=None) -> None:
        await self._fix_old()
        now = time.time()
        if self.register and self.register[0]["ts"] < now - REGISTER_S:
            self.register = [r for r in self.register if r["ts"] >= now - REGISTER_S]
            self._reg_store.async_delay_save(self._reg_data, 5)
        for s in list(self.shares.values()):
            if s["state"] == "open" and now >= s["expires"]:
                await self.close(s["id"], "verlopen")
            elif s["state"] != "open" and now - s.get("closed", now) > KEEP_CLOSED_S:
                self.shares.pop(s["id"], None)
                self._save()
        # resten van dossiers die niet meer bestaan
        keep = {s["id"] for s in self.open_shares()}
        await self.hass.async_add_executor_job(self._sweep, keep)

    def _sweep(self, keep: set[str]) -> None:
        if self.folder.exists():
            for d in self.folder.iterdir():
                if d.name not in keep:
                    shutil.rmtree(d, True)

    # ---------- beheer ----------
    async def create(self, user, *, title: str, reason: str, channels: list[int], start: int, end: int,
                     hint: int | None, hours: int, viewers: list[str], contacts: list[str] = ()) -> tuple[dict, list[dict]]:
        if not self._loaded:
            raise ShareError("Home Assistant start nog. Probeer over een minuut opnieuw.")
        now = int(time.time())
        title, reason = _clean(title, 80), _clean(reason, 300)
        people = {c["name"]: c["phone"] for c in map(self._contact, contacts)}
        people.update({n: None for n in (_clean(v, 60) for v in viewers) if n and n not in people})
        names = list(people)
        end = min(end, now - 10)
        chans = [c for c in (self.coord.channel(ch) for ch in dict.fromkeys(channels)) if c]
        if not title or len(reason) < 5:
            raise ShareError("Vul een titel en een reden in.")
        if not chans:
            raise ShareError("Kies minstens een camera.")
        if end - start < 60:
            raise ShareError("Het venster moet minstens een minuut duren en in het verleden liggen.")
        if end - start > MAX_WINDOW_S or (end - start) * len(chans) > MAX_CAMERA_S:
            raise ShareError("Te groot: maximaal 12 uur, en 24 uur beeld voor alle camera's samen.")
        if start < now - MAX_AGE_S:
            raise ShareError(TOO_OLD)
        if start + MAX_AGE_S - now < 3600:
            raise ShareError("Deze beelden zijn bijna 30 dagen oud en vervallen binnen het uur.")
        if not names:
            raise ShareError("Vul minstens een kijker in.")
        if len(names) > MAX_VIEWERS:
            raise ShareError(f"Maximaal {MAX_VIEWERS} kijkers per dossier.")
        step = await self._check_room((end - start) * len(chans))
        try:
            await self.coord.client.ensure_clock()
        except VigiError as e:
            raise ShareError(str(e)) from e
        sid = secrets.token_hex(6)
        share = {"id": sid, "step": step, "title": title, "reason": reason, "start": int(start), "end": int(end),
                 "channels": [{"channel": c["channel"], "name": c["name"]} for c in chans],
                 "hint": int(hint) if hint and start <= hint <= end else None, "created": now,
                 "created_by": user.name or user.id, "expires": min(now + max(1, min(hours, 14 * 24)) * 3600, int(start) + MAX_AGE_S),
                 "state": "open", "viewers": [], "moments": [], "clock": 1,
                 "unsure": self.coord.clock.unsure(start, end)}
        keys = []
        for n in names:
            v, key = await self._new_viewer(n, people[n])
            share["viewers"].append(v)
            keys.append(key)
        self.shares[sid] = share
        await self._store.async_save(self._data())
        self._audit(f"dossier \"{title}\" gemaakt door {share['created_by']} voor {', '.join(names)}")
        self.note(share["created_by"], "dossier gemaakt", share)
        self._start_prep(share)
        return share, keys

    async def _check_room(self, seconds: int) -> float:
        """Vooraf weigeren als het niet past, ook rekening houdend met dossiers die nog klaargezet worden.
        Geeft de tijd tussen twee foto's: grote dossiers krijgen er minder, zodat er plaats blijft voor een volgend."""
        busy = sum((p.get("total", 0) - p.get("done", 0) - p.get("failed", 0)) * PIECE_S / self.shares.get(sid, {}).get("step", LONG_STEP_S)
                   for sid, p in self.prep.items() if p.get("state") == "bezig") * PHOTO_BYTES
        free, used = await self.hass.async_add_executor_job(self.usage)
        left = min(free - MIN_FREE, MAX_BYTES - used)
        step = STEP_S if busy + seconds / STEP_S * PHOTO_BYTES <= left / 2 else LONG_STEP_S
        need = busy + seconds / step * PHOTO_BYTES
        if need > free - MIN_FREE:
            raise ShareError(f"Te weinig vrije schijfruimte op Home Assistant: dit dossier vraagt tot {_gb(need)} GB en er moet {_gb(MIN_FREE)} GB vrij blijven. Nu is {_gb(free)} GB vrij.")
        if need > MAX_BYTES - used:
            raise ShareError(f"Alle dossiers samen mogen {_gb(MAX_BYTES)} GB innemen. In gebruik is {_gb(used)} GB, dit dossier vraagt tot {_gb(need)} GB. Stop eerst een ouder dossier of kies een korter venster.")
        return step

    def _contact(self, cid: str) -> dict:
        try:
            return self.messenger.get(cid)
        except MessageError as e:
            raise ShareError(str(e)) from e

    async def _new_viewer(self, name: str, phone: str | None = None) -> tuple[dict, dict]:
        v = {"id": secrets.token_hex(5), "name": name, "phone": phone, "seen": {}, "log": []}
        return v, await self._new_key(v)

    async def _new_key(self, v: dict) -> dict:
        """Nieuwe link en code; de vorige vervallen meteen. Enkel de hashes blijven bewaard."""
        token, code, salt = secrets.token_urlsafe(24), f"{secrets.randbelow(10**6):06d}", secrets.token_hex(16)
        v.update(token=_h(token), salt=salt, code=await self.hass.async_add_executor_job(_code_h, code, salt),
                 fails=0, fails_total=0, locked=0, session=None, revoked=False, code_until=None, codes=[], sent=None)
        return {"viewer": v["id"], "name": v["name"], "token": token, "code": code}

    def get(self, sid: str) -> dict:
        s = self.shares.get(sid)
        if not s:
            raise ShareError("Dit dossier bestaat niet meer.")
        return s

    def _viewer(self, s: dict, vid: str) -> dict:
        v = next((v for v in s["viewers"] if v["id"] == vid), None)
        if not v:
            raise ShareError("Deze kijker bestaat niet.")
        return v

    async def add_viewer(self, sid: str, name: str, contact: str | None = None) -> dict:
        s = self.get(sid)
        c = self._contact(contact) if contact else {"name": _clean(name, 60), "phone": None}
        name = c["name"]
        if not self.is_open(s):
            raise ShareError("Dit dossier is gesloten.")
        if not name or any(v["name"] == name for v in s["viewers"]):
            raise ShareError("Vul een naam in die nog niet in de lijst staat.")
        if len(s["viewers"]) >= MAX_VIEWERS:
            raise ShareError(f"Maximaal {MAX_VIEWERS} kijkers per dossier.")
        v, key = await self._new_viewer(name, c["phone"])
        s["viewers"].append(v)
        await self._store.async_save(self._data())
        return key

    async def renew(self, sid: str, vid: str) -> dict:
        s = self.get(sid)
        if not self.is_open(s):
            raise ShareError("Dit dossier is gesloten.")
        v = self._viewer(s, vid)
        key = await self._new_key(v)
        self._log(v, "nieuwe link en code")
        await self._store.async_save(self._data())
        return key

    def message(self, s: dict, name: str, intro: str, link: str) -> str:
        tot = dt_util.as_local(dt_util.utc_from_timestamp(s["expires"]))
        return (f"Dag {name},\n\n{intro}\n\n{link}\n\nOpen de link op je gsm. Je krijgt dan via WhatsApp een code. "
                f"De link werkt tot {tot:%d/%m} om {tot:%Hu%M}, enkel op het eerste toestel waarop je hem opent. Stuur hem niet door.")

    async def send_link(self, sid: str, vid: str, intro: str, base: str | None) -> None:
        """Nieuwe link maken en via WhatsApp versturen. De code gaat pas mee als de kijker hem zelf vraagt."""
        s = self.get(sid)
        if not self.is_open(s):
            raise ShareError("Dit dossier is gesloten.")
        v = self._viewer(s, vid)
        if not v.get("phone"):
            raise ShareError(f"Van {v['name']} is geen gsm-nummer gekend.")
        if not base:
            raise ShareError("Home Assistant heeft geen adres van buitenaf. Stel dat in bij Instellingen, Systeem, Netwerk.")
        if not self.messenger.ready:       # voor de oude link vervalt
            raise ShareError("WhatsApp is niet beschikbaar in Home Assistant. Kopieer de link en de code.")
        intro = "\n".join(_clean(x, 300) for x in str(intro or "").splitlines()).strip()[:500] or INTRO
        key = await self._new_key(v)
        await self._store.async_save(self._data())
        link = f"{base.rstrip('/')}/api/btechnics_vigi/kijk#{key['token']}"
        try:
            await self.messenger.async_send(v["phone"], self.message(s, v["name"], intro, link))
        except MessageError as e:
            self._log(v, "link versturen via WhatsApp mislukt")
            raise ShareError(f"{v['name']}: {e} Lukt het niet, maak dan een nieuwe link en stuur die zelf door.") from e
        v["sent"] = int(time.time())
        self._log(v, "link verstuurd via WhatsApp")
        await self._store.async_save(self._data())

    async def send_code(self, s: dict, v: dict) -> None:
        """De kijker vraagt zijn code op: een nieuwe, naar het nummer uit de lijst en 10 minuten geldig."""
        now = time.time()
        if not v.get("phone"):
            raise ShareError("Vraag de code aan je verantwoordelijke.")
        if v["session"]:
            raise ShareError("Deze link is al in gebruik op een ander toestel. Vraag een nieuwe link.")
        codes = v.setdefault("codes", [])
        if codes and now - codes[-1] < CODE_WAIT_S:
            raise ShareError(f"Er is net een code verstuurd. Een nieuwe vragen kan over {int(CODE_WAIT_S - now + codes[-1]) + 1} seconden.")
        if len(codes) >= MAX_CODES or v["fails_total"] >= TRIES_TOTAL:
            raise ShareError("Te veel codes gevraagd. Vraag een nieuwe link aan je verantwoordelijke.")
        codes.append(int(now))             # eerst tellen: gelijktijdige aanvragen geven maar een bericht
        token = v["token"]
        code, salt = f"{secrets.randbelow(10**6):06d}", secrets.token_hex(16)
        hashed = await self.hass.async_add_executor_job(_code_h, code, salt)
        if v["token"] != token or v["session"]:     # intussen een nieuwe link of al aangemeld
            raise ShareError("Vernieuw de pagina en probeer opnieuw.")
        v.update(salt=salt, code=hashed, code_until=int(now) + CODE_S)
        try:
            await self.messenger.async_send(v["phone"], f"Je code is {code}. Geef hem in op de pagina met de camerabeelden. "
                                                        "Hij werkt 10 minuten. Deel hem met niemand.")
        except MessageError as e:
            self._log(v, "code versturen via WhatsApp mislukt")
            raise ShareError("De code versturen lukt nu niet. Probeer straks opnieuw of vraag hulp aan je verantwoordelijke.") from e
        self._log(v, "code gevraagd en verstuurd")
        self.note(v["name"], "code gevraagd, verstuurd via WhatsApp", s)
        await self._store.async_save(self._data())

    async def revoke(self, sid: str, vid: str) -> None:
        v = self._viewer(self.get(sid), vid)
        v["revoked"], v["session"] = True, None
        self._log(v, "toegang gestopt")
        await self._store.async_save(self._data())

    async def close(self, sid: str, state: str = "gestopt", who: str = "automatisch") -> None:
        s = self.get(sid)
        if s["state"] == "open":
            s["state"], s["closed"] = state, int(time.time())
            for v in s["viewers"]:
                v["session"] = v["phone"] = None       # het nummer is niet meer nodig
            self._audit(f"dossier \"{s['title']}\" {state}, foto's gewist")
            self.note(who, f"dossier {state}, foto's gewist", s)
        await self._stop_prep(sid)
        await self._stop_frags(sid)
        self.frames.pop(sid, None)
        self.prep.pop(sid, None)
        await self.hass.async_add_executor_job(shutil.rmtree, str(self.folder / sid), True)
        await self._store.async_save(self._data())

    async def delete(self, sid: str, who: str = "automatisch") -> None:
        await self.close(sid, who=who)
        self.note(who, "verslag verwijderd", self.get(sid))
        self.shares.pop(sid, None)
        await self._store.async_save(self._data())

    def _channels(self, s: dict) -> list[dict]:
        """Camera's van een dossier met hun huidige naam; is de camera weg, dan de naam van toen."""
        return [{**c, "name": (self.coord.channel(c["channel"]) or c)["name"]} for c in s["channels"]]

    def admin_view(self, s: dict) -> dict:
        """Voor de kaart: alles behalve de hashes."""
        hide = ("token", "salt", "code", "session", "phone", "codes", "code_until")
        return {**{k: v for k, v in s.items() if k != "viewers"}, "channels": self._channels(s), "open": self.is_open(s),
                "viewers": [{**{k: x for k, x in v.items() if k not in hide}, "device": bool(v.get("session")), "wa": bool(v.get("phone"))}
                            for v in s["viewers"]],
                "prep": self.progress(s["id"])}

    def progress(self, sid: str) -> dict:
        p = self.prep.get(sid) or {}
        return {"state": p.get("state", "gesloten"), "total": p.get("total", 0), "done": p.get("done", 0),
                "failed": p.get("failed", 0), "error": p.get("error"),
                "photos": sum(len(x) for x in self.frames.get(sid, {}).values())}

    # ---------- logboek ----------
    @callback
    def note(self, who: str, what: str, s: dict | None = None) -> dict:
        """Regel in het register: wie, wat, wanneer en in welk dossier. Blijft een jaar, los van het dossier."""
        r = {"ts": int(time.time()), "who": who, "what": what, "share": s["id"] if s else None, "title": s["title"] if s else None}
        self.register = (self.register + [r])[-REGISTER_MAX:]
        self._reg_store.async_delay_save(self._reg_data, 5)
        return r

    @callback
    def viewed(self, uid: str, who: str, s: dict) -> None:
        """Een beheerder bekijkt foto's: een regel per half uur kijken, met het aantal foto's."""
        now, key = time.time(), (uid, s["id"])
        last, r = self._viewed.get(key, (0, None))
        if r is None or now - last > VIEW_GAP_S:
            r = self.note(who, "foto's bekeken als beheerder", s)
            r["n"] = 0
        r["n"] += 1
        self._viewed[key] = (now, r)
        self._reg_store.async_delay_save(self._reg_data, 5)

    @callback
    def _log(self, v: dict, what: str) -> None:
        v["log"] = (v["log"] + [[int(time.time()), what]])[-300:]
        self._save()

    @callback
    def _audit(self, msg: str) -> None:
        _LOGGER.info("Btechnics VIGI: %s", msg)
        try:
            from homeassistant.components.logbook import async_log_entry  # noqa: PLC0415
            async_log_entry(self.hass, "Btechnics VIGI", msg, DOMAIN)
        except Exception:  # noqa: BLE001  logboek niet geladen
            pass

    def _notify(self, sid: str, msg: str) -> None:
        # zonder titel, naam of tijdstip: elke gebruiker van HA ziet deze melding
        from homeassistant.components.persistent_notification import async_create  # noqa: PLC0415
        async_create(self.hass, msg + " Open Camera's, tabblad Dossiers.", "Camerabeelden", f"{DOMAIN}_{sid}")

    # ---------- toegang van een kijker ----------
    def throttled(self, ip: str | None) -> bool:
        """Onbekende links proberen: max 20 per 10 min per adres."""
        now = time.time()
        for k in [k for k, x in self._bad.items() if x[-1] < now - 600]:
            self._bad.pop(k)
        return len([t for t in self._bad.get(ip or "", []) if t > now - 600]) >= 20

    def find(self, token: str) -> tuple[dict, dict] | None:
        th = _h(token or "")
        for s in self.open_shares():
            for v in s["viewers"]:
                if secrets.compare_digest(v["token"], th) and not v["revoked"]:
                    return s, v
        return None

    def bad_token(self, ip: str | None) -> None:
        self._bad.setdefault(ip or "", []).append(time.time())
        self._bad[ip or ""] = self._bad[ip or ""][-40:]

    async def unlock(self, s: dict, v: dict, code: str) -> str:
        """Code nakijken. Geeft het geheim voor de cookie; de link hangt dan vast aan dit toestel."""
        now = time.time()
        if v["fails_total"] >= TRIES_TOTAL:
            raise ShareError("Te veel foute codes. Vraag een nieuwe link.")
        if v["locked"] > now:
            raise ShareError(f"Te veel foute codes. Probeer opnieuw over {int((v['locked'] - now) // 60) + 1} minuten.")
        # eerst tellen, dan rekenen: gelijktijdige pogingen komen anders samen voorbij de grens
        v["fails"] += 1
        v["fails_total"] += 1
        if v["fails"] >= TRIES:
            v["locked"], v["fails"] = now + LOCK_S, 0
        salt = v["salt"]
        got = await self.hass.async_add_executor_job(_code_h, re.sub(r"\D", "", str(code))[:6], salt)
        if v["salt"] != salt or v["revoked"] or not secrets.compare_digest(got, v["code"]):
            self._log(v, "foute code")
            left = TRIES - v["fails"]
            if v.get("phone") and not v.get("codes") and v.get("sent"):
                raise ShareError("Vraag eerst je code op.")
            raise ShareError("De code klopt niet." + (f" Nog {left} pogingen." if 0 < left < TRIES else ""))
        if v.get("code_until") and now > v["code_until"]:
            raise ShareError("Deze code is vervallen. Vraag een nieuwe.")
        v["fails"] = v["fails_total"] = v["locked"] = 0
        if v["session"]:
            self._log(v, "geweigerd: ander toestel")
            raise ShareError("Deze link is al in gebruik op een ander toestel. Vraag een nieuwe link.")
        secret = secrets.token_urlsafe(24)
        v["session"] = _h(secret)
        v.setdefault("opened", int(now))
        self._log(v, "aangemeld")
        self._audit(f"dossier \"{s['title']}\" geopend door {v['name']}")
        self.note(v["name"], "dossier geopend als kijker", s)
        await self._store.async_save(self._data())
        return secret

    @staticmethod
    def session_ok(v: dict, secret: str | None) -> bool:
        return bool(secret and v["session"]) and secrets.compare_digest(v["session"], _h(secret))

    @callback
    def accept(self, v: dict) -> None:
        if not v.get("accepted"):
            v["accepted"] = int(time.time())
            self._log(v, "discretieplicht bevestigd")

    def viewer_view(self, s: dict, v: dict) -> dict:
        base = {"title": s["title"], "name": v["name"], "expires": s["expires"], "accepted": bool(v.get("accepted")),
                "tz": self.hass.config.time_zone, "place": self.hass.config.location_name}
        if not v.get("accepted"):
            return base
        fr = self.frames.get(s["id"], {})
        return {**base, "start": s["start"], "end": s["end"], "hint": v.get("hint") or s["hint"], "unsure": bool(s.get("unsure")), "prep": self.progress(s["id"]),
                "channels": [{**c, "frames": [t - s["start"] for t in fr.get(c["channel"], [])]} for c in self._channels(s)],
                "moments": [{k: m[k] for k in ("id", "channel", "ts", "x", "y", "note")}
                            for m in s["moments"] if m["viewer"] == v["id"]]}

    @callback
    def set_hint(self, s: dict, v: dict, ts: int) -> None:
        if s["start"] <= ts <= s["end"]:
            v["hint"] = int(ts)
            self._save()

    async def photo(self, s: dict, ch: int, ts: int, v: dict | None) -> bytes | None:
        """Foto; voor een kijker met de naam erin gebrand, voor de beheerder zonder."""
        have = self.frames.get(s["id"], {}).get(ch, [])
        if v is None and have:           # een aangeduid tijdstip ligt vaak tussen twee foto's
            near = min(have, key=lambda t: abs(t - ts))
            ts = near if abs(near - ts) <= 15 else ts
        if ts not in have:
            return None
        path = self.folder / s["id"] / str(ch) / f"{ts}.jpg"
        try:
            if v is None:
                return await self.hass.async_add_executor_job(path.read_bytes)
            data = await self.hass.async_add_executor_job(watermark, path, *self._marks(v, ts))
        except OSError:
            return None
        seen = v["seen"].setdefault(str(ch), {"n": 0, "from": ts, "to": ts})
        seen["n"] += 1
        seen["from"], seen["to"], seen["last"] = min(seen["from"], ts), max(seen["to"], ts), int(time.time())
        self._save()
        return data

    # ---------- vloeiend fragment ----------
    async def strook(self, s: dict, v: dict, ch: int, ts: list[int]) -> bytes | None:
        have = set(self.frames.get(s["id"], {}).get(ch, []))
        if not 0 < len(ts) <= STRIP or not have.issuperset(ts):
            return None
        try:
            data = await self.hass.async_add_executor_job(
                strip, [self.folder / s["id"] / str(ch) / f"{t}.jpg" for t in ts], self._marks(v, ts[0])[0])
        except OSError:
            return None
        if ch not in v.setdefault("small", []):
            v["small"].append(ch)
            self._log(v, f"kleine foto's geladen: {next(c['name'] for c in self._channels(s) if c['channel'] == ch)}")
            self._save()
        return data

    @staticmethod
    def _marks(v: dict, ts: float) -> tuple[str, str]:
        """Tekst over het beeld, en het uur van de opname voor het balkje."""
        shot = dt_util.as_local(dt_util.utc_from_timestamp(ts))
        return (f"{v['name']}, bekeken {dt_util.now():%d/%m/%Y %H:%M}\nVertrouwelijk, niet verspreiden  {v['id'][:6]}",
                f"Opname {shot:%d/%m/%Y %H:%M:%S}")

    async def fragment(self, s: dict, v: dict, ch: int, ts: int) -> dict:
        """Stand van het fragment rond dit moment; de eerste vraag start het klaarzetten."""
        if ch not in [c["channel"] for c in s["channels"]] or not s["start"] <= ts <= s["end"]:
            raise ShareError("Dit tijdstip valt buiten het dossier.")
        have = self.frames.get(s["id"], {}).get(ch, [])
        if not have or min(abs(t - ts) for t in have) > 15:
            raise ShareError("Hier zijn geen beelden.")
        frags = self.frags.setdefault(s["id"], {})
        # ruim binnen een fragment dat er al is, of aan de rand van het venster: hetzelfde fragment
        f = next((x for x in frags.values() if x["channel"] == ch and x["state"] != "fout"
                  and x["start"] + (0 if x["start"] == s["start"] else 5) <= ts <= x["end"] - (0 if x["end"] == s["end"] else 5)), None)
        if not f:
            if len([x for x in frags.values() if x["state"] != "fout"]) >= MAX_FRAGS:
                raise ShareError("Er zijn al te veel fragmenten in dit dossier. Bekijk een fragment dat je eerder opende.")
            if await self.hass.async_add_executor_job(self._size_left) <= 0:
                raise ShareError("Te weinig vrije schijfruimte voor een fragment.")
            a = max(s["start"], min(ts - FRAG_S // 2, s["end"] - FRAG_S))
            b = min(s["end"], a + FRAG_S)
            f = {"id": f"{ch}_{a}", "channel": ch, "start": a, "end": b, "state": "bezig", "frames": [], "by": set()}
            frags[f["id"]] = f
            f["task"] = self.coord.entry.async_create_background_task(self.hass, self._make_fragment(s, f), f"{DOMAIN} fragment {f['id']}")
        if f["state"] == "klaar" and v["id"] not in f["by"]:
            f["by"].add(v["id"])
            cam = next(c["name"] for c in self._channels(s) if c["channel"] == ch)
            wat = f"fragment bekeken: {cam} {dt_util.as_local(dt_util.utc_from_timestamp(f['start'])):%d/%m %H:%M:%S}"
            self._log(v, wat)
            self.note(v["name"], wat, s)
            self._save()
        return {k: f[k] for k in ("id", "channel", "start", "end", "state", "frames")}

    def _frag_dir(self, sid: str, f: dict) -> Path:
        return self.folder / sid / str(f["channel"]) / f"f{f['start']}"

    async def _make_fragment(self, s: dict, f: dict) -> None:
        slots, d = self.coord.clips._slots, self._frag_dir(s["id"], f)  # noqa: SLF001
        try:
            async with self._frag_lock:
                for poging in range(4):
                    await slots.acquire(_FragJob())
                    try:
                        frames, err = await self._run_fragment(f, d)
                    finally:
                        slots.release()
                    if frames:
                        f["frames"], f["state"] = frames, "klaar"
                        return
                    _LOGGER.debug("Fragment %s poging %s: %s", f["id"], poging + 1, err[-300:])
                    await asyncio.sleep(2 + 2 * poging)
            f["state"] = "fout"
        except asyncio.CancelledError:
            f["state"] = "fout"
            raise
        except Exception as e:  # noqa: BLE001  de kijker krijgt een melding, de oorzaak staat in het logboek
            f["state"] = "fout"
            _LOGGER.warning("Fragment klaarzetten mislukt: %s", _mask(str(e))[:300])
        finally:
            if f["state"] == "fout":
                await self.hass.async_add_executor_job(shutil.rmtree, str(d), True)

    async def _run_fragment(self, f: dict, d: Path) -> tuple[list[int], str]:
        """Alle beelden decoderen en er 5 per seconde bewaren. Lage voorrang en 2 threads: HA zelf gaat voor."""
        def _mk() -> None:
            shutil.rmtree(d, True)
            d.mkdir(parents=True)
        await self.hass.async_add_executor_job(_mk)
        await self.coord.client.ensure_clock()
        nice = await self.hass.async_add_executor_job(shutil.which, "nice")
        dur = f["end"] - f["start"]
        proc = await asyncio.create_subprocess_exec(
            *([nice, "-n", "10"] if nice else []), self.coord.clips._binary(), "-hide_banner", "-nostdin", "-y",  # noqa: SLF001
            "-threads", "2", "-rtsp_transport", "tcp", "-timeout", "15000000",
            "-i", self.coord.client.replay_url(f["channel"], f["start"], f["end"]), "-map", "0:v:0", "-t", str(dur),
            "-vf", f"setpts=PTS-STARTPTS,fps={FRAG_FPS},scale={WIDTH}:-2:flags=area,settb=1/1000",
            "-fps_mode", "passthrough", "-enc_time_base", "1/1000", "-q:v", "5", "-frame_pts", "1", "-f", "image2",
            str(d / "%d.jpg"), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        try:
            # de Pi mag er langer over doen dan het fragment duurt, maar niet blijven hangen
            _, err = await asyncio.wait_for(proc.communicate(), timeout=dur + 90)
        except asyncio.TimeoutError:
            return [], "timed out"
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        frames = await self.hass.async_add_executor_job(
            lambda: sorted(int(x.stem) for x in d.glob("*.jpg") if x.stat().st_size and int(x.stem) <= dur * 1000))
        # half afgebroken: opnieuw, een stil gat valt niet op
        if proc.returncode != 0 or len(frames) < dur * FRAG_FPS * 0.6:
            return [], _mask(err.decode(errors="replace"))
        return frames, ""

    async def fragment_photo(self, s: dict, v: dict, fid: str, ms: int) -> bytes | None:
        f = self.frags.get(s["id"], {}).get(fid)
        if not f or ms not in f["frames"]:
            return None
        text, shot = self._marks(v, f["start"] + ms / 1000)
        try:
            return await self.hass.async_add_executor_job(watermark, self._frag_dir(s["id"], f) / f"{ms}.jpg", text, shot)
        except OSError:
            return None

    async def _stop_frags(self, sid: str) -> None:
        tasks = [f["task"] for f in self.frags.pop(sid, {}).values() if not f["task"].done()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def add_moment(self, s: dict, v: dict, channel: int, ts: int, x, y, note: str) -> dict:
        if channel not in [c["channel"] for c in s["channels"]] or not s["start"] <= ts <= s["end"]:
            raise ShareError("Dit tijdstip valt buiten het dossier.")
        if sum(m["viewer"] == v["id"] for m in s["moments"]) >= MAX_MOMENTS:
            raise ShareError("Je hebt al te veel momenten aangeduid.")
        pos = (round(min(1, max(0, float(x))), 4), round(min(1, max(0, float(y))), 4)) if x is not None and y is not None else (None, None)
        m = {"id": secrets.token_hex(4), "viewer": v["id"], "name": v["name"], "channel": channel, "ts": int(ts),
             "x": pos[0], "y": pos[1], "note": _clean(note, 500), "created": int(time.time())}
        s["moments"].append(m)
        self._log(v, "moment aangeduid")
        self._notify(s["id"], "Een kijker duidde een moment aan in een dossier.")
        return m

    def del_moment(self, s: dict, v: dict, mid: str) -> None:
        n = len(s["moments"])
        s["moments"] = [m for m in s["moments"] if not (m["id"] == mid and m["viewer"] == v["id"])]
        if len(s["moments"]) < n:
            self._log(v, "aanduiding verwijderd")

    # ---------- foto's klaarzetten ----------
    @callback
    def _start_prep(self, s: dict) -> None:
        sid = s["id"]
        self.prep[sid] = {"state": "bezig", "total": 0, "done": 0, "failed": 0, "error": None}
        self.frames[sid] = {c["channel"]: [] for c in s["channels"]}
        self._tasks[sid] = self.coord.entry.async_create_background_task(self.hass, self._prepare(s), f"{DOMAIN} dossier {sid}")

    async def restart_prep(self, sid: str) -> None:
        s = self.get(sid)
        if self.is_open(s):
            await self._stop_prep(sid)
            self._start_prep(s)

    async def _stop_prep(self, sid: str) -> None:
        t = self._tasks.pop(sid, None)
        if t and not t.done():
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)

    @callback
    def pressure(self) -> None:
        """Iemand wil zelf een opname bekijken en alle plaatsen zijn bezet: het laatst gestarte deel stopt en komt later terug."""
        for i in sorted(self._running, key=lambda r: -r[0]):
            if not i[2].get("weg") and i[1].returncode is None:
                i[2]["weg"] = True
                i[1].kill()
                return

    async def _pieces(self, s: dict) -> list[tuple[int, int, int]]:
        tz = dt_util.get_default_time_zone()
        d, last = datetime.fromtimestamp(s["start"], tz).date(), datetime.fromtimestamp(s["end"], tz).date()
        days = []
        while d <= last:
            days.append(d.strftime("%Y%m%d"))
            d += timedelta(days=1)
        out = []
        for c in s["channels"]:
            parts = []
            for day in days:
                for seg in await self.coord.client.record_search(c["channel"], day):
                    parts += seg["parts"]
            # een stuk over middernacht kan bij beide dagen staan
            merged: list[list[int]] = []
            for a, b in sorted(parts):
                if merged and a <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            out += [(c["channel"], a, b) for a, b in split_pieces(merged, s["start"], s["end"], PIECE_S)]
        return out

    async def _prepare(self, s: dict) -> None:
        sid, p = s["id"], self.prep[s["id"]]
        try:
            for poging in range(6):
                try:
                    await self.coord.client.ensure_clock()
                    todo = await self._pieces(s)
                    break
                except VigiError as e:
                    if poging == 5:
                        raise
                    p["error"] = f"recorder antwoordt niet ({e}), opnieuw proberen"
                    await asyncio.sleep(10 * (poging + 1))
            p["error"] = None
            p["total"] = len(todo)
            if not todo:
                p.update(state="fout", error="Geen opnames in dit venster.")
                return
            left = []
            for item in todo:
                if await self.hass.async_add_executor_job(self._existing, sid, item):
                    p["done"] += 1
                else:
                    left.append(item)
            over = self._overview(s, left)
            workers = [asyncio.ensure_future(self._worker(s, left, p, over)) for _ in range(WORKERS)]
            try:
                await asyncio.gather(*workers)
            finally:
                for w in workers:
                    w.cancel()
                await asyncio.gather(*workers, return_exceptions=True)
            n = sum(len(x) for x in self.frames[sid].values())
            if not n:
                p.update(state="fout", error=p["error"] or "Er konden geen foto's gemaakt worden.")
            else:
                p["state"] = "klaar"
                if not s.get("ready"):
                    s["ready"] = int(time.time())
                    self._save()
                    self._notify(sid, "Een dossier met camerabeelden is klaar.")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001  fout naar de kaart
            p.update(state="fout", error=_mask(str(e))[:200])
            _LOGGER.warning("Dossier %s klaarzetten mislukt: %s", sid, _mask(str(e))[:300])

    def _existing(self, sid: str, item: tuple[int, int, int]) -> bool:
        """Deel al gemaakt voor een herstart van HA (de map overleeft een gewone herstart)."""
        ch, a, b = item
        d = self.folder / sid / str(ch)
        if not (d / f"{a}_{b}.ok").exists():
            return False
        ts = sorted(int(f.stem) for f in d.glob("*.jpg") if a <= int(f.stem) < b)
        self.hass.loop.call_soon_threadsafe(self._add_frames, sid, ch, ts)
        return True

    @callback
    def _add_frames(self, sid: str, ch: int, ts: list[int]) -> None:
        have = self.frames.get(sid, {}).get(ch)
        if have is not None:
            for t in ts:
                if t not in have:
                    insort(have, t)

    def _next(self, s: dict, left: list) -> tuple[int, int, int]:
        """Eerst rond de vermoedelijke tijdstippen, anders van voor naar achter."""
        hints = [h for h in [s["hint"], *(v.get("hint") for v in s["viewers"])] if h]
        i = min(range(len(left)), key=lambda k: min((abs((left[k][1] + left[k][2]) / 2 - h) for h in hints), default=left[k][1]))
        return left.pop(i)

    def _overview(self, s: dict, left: list) -> list[tuple[int, int, int]]:
        """Plekken voor het overzicht (kanaal, tijdstip, einde van dat deel), de dringendste achteraan.

        De recorder speelt nooit sneller dan echt, maar een replay openen duurt maar 0,3 s (gemeten 24/12/2026). Losse
        foto's over het hele venster geven dus na een minuut al een bruikbaar beeld, het klaarzetten vult daarna aan."""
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

        def _has() -> bool:
            d.mkdir(parents=True, exist_ok=True)
            return out.exists()
        if not await self.hass.async_add_executor_job(_has):
            proc = await asyncio.create_subprocess_exec(
                self.coord.clips._binary(), "-hide_banner", "-nostdin", "-y", "-skip_frame", "nokey",  # noqa: SLF001
                "-rtsp_transport", "tcp", "-timeout", "5000000", "-analyzeduration", "500000", "-probesize", "500000",
                "-i", self.coord.client.replay_url(ch, ts, min(end, ts + 10)), "-map", "0:v:0", "-frames:v", "1",
                "-vf", f"scale={WIDTH}:-2:flags=area", "-q:v", "5", "-f", "image2", "-update", "1", str(tmp),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            run = (time.monotonic(), proc, {})
            self._running.append(run)
            try:
                await asyncio.wait_for(proc.wait(), 10)
            except asyncio.TimeoutError:
                pass
            finally:
                self._running.remove(run)
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()

            def _keep() -> bool:
                if proc.returncode == 0 and tmp.exists() and tmp.stat().st_size:
                    tmp.replace(out)
                    return True
                tmp.unlink(missing_ok=True)
                return False
            if not await self.hass.async_add_executor_job(_keep):
                return False
        self._add_frames(sid, ch, [ts])
        return True

    async def _worker(self, s: dict, left: list, p: dict, over: list) -> None:
        slots = self.coord.clips._slots  # noqa: SLF001
        mis = 0
        while over and mis < 5:            # lukt het niet, dan gewoon verder met de volledige delen
            job = _Job()
            await slots.acquire(job)
            try:
                if over:
                    mis = 0 if await self._grab(s["id"], *over.pop()) else mis + 1
            finally:
                slots.release()
        while left:
            if await self.hass.async_add_executor_job(self._size_left) <= 0:
                raise ShareError("te weinig vrije schijfruimte op Home Assistant")
            job = _Job()
            await slots.acquire(job)
            if not left:      # intussen klaar
                slots.release()
                return
            item = self._next(s, left)
            tries = p.setdefault("tries", {})
            try:
                res, err = await self._extract(s["id"], item, s.get("step", LONG_STEP_S))
            except BaseException:
                left.append(item)
                raise
            finally:
                slots.release()
            if res == "ok":
                p["done"] += 1
                continue
            if res == "weg":                      # plaats afgestaan
                left.append(item)
                await asyncio.sleep(2)
                continue
            tries[item] = tries.get(item, 0) + 1
            _LOGGER.debug("Dossier %s deel %s poging %s: %s", s["id"], item, tries[item], err[-300:])
            if tries[item] < (10 if _BUSY_RE.search(err) else 4):
                left.append(item)
                await asyncio.sleep(min(30, 3 * tries[item]))
            else:
                p["failed"] += 1
                p["error"] = f"{p['failed']} van {p['total']} delen lukten niet of zijn onvolledig"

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

    async def _extract(self, sid: str, item: tuple[int, int, int], step: float) -> tuple[str, str]:
        """Een deel ophalen en foto's bewaren: ok, weg (plaats afgestaan), kort (stroom brak af, foto's tot daar) of fout."""
        ch, a, b = item
        d = self.folder / sid / str(ch)
        work = d / f"{a}.tmp"

        def _mk() -> None:
            shutil.rmtree(work, True)
            work.mkdir(parents=True)
        await self.hass.async_add_executor_job(_mk)
        flag: dict = {}
        await self.coord.client.ensure_clock()
        proc = await asyncio.create_subprocess_exec(
            self.coord.clips._binary(), "-hide_banner", "-nostdin", "-y", "-skip_frame", "nokey",  # noqa: SLF001
            "-rtsp_transport", "tcp", "-timeout", "15000000", "-i", self.coord.client.replay_url(ch, a, b),
            "-map", "0:v:0", "-t", str(b - a),
            "-vf", f"setpts=PTS-STARTPTS,select='isnan(prev_selected_t)+gte(t-prev_selected_t,{step})',"
                   f"scale={WIDTH}:-2:flags=area,settb=1/1000",
            "-fps_mode", "passthrough", "-enc_time_base", "1/1000", "-q:v", "5", "-frame_pts", "1", "-f", "image2",
            str(work / "%d.jpg"), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        run = (time.monotonic(), proc, flag)
        self._running.append(run)
        tail = b""
        t0 = shown = time.monotonic()
        got: list[int] = []

        def _move(keep: int) -> list[int]:
            """Foto's die af zijn op hun plaats zetten; de laatste (keep) wordt misschien nog geschreven."""
            ts = []
            for ms in sorted(int(f.stem) for f in work.glob("*.jpg"))[:-keep or None]:
                f, t = work / f"{ms}.jpg", a + round(ms / 1000)
                if t < b and f.stat().st_size:
                    f.replace(d / f"{t}.jpg")
                    ts.append(t)
            return ts
        try:
            while True:
                chunk = await asyncio.wait_for(proc.stderr.read(4096), timeout=60)
                if chunk and time.monotonic() - shown > 4:      # niet wachten tot heel het deel af is
                    shown = time.monotonic()
                    new = await self.hass.async_add_executor_job(_move, 1)
                    got += new
                    self._add_frames(sid, ch, new)
                if not chunk:
                    break
                tail = (tail + chunk)[-4000:]
                if time.monotonic() - t0 > (b - a) + 120:   # de recorder stopt niet vanzelf op endtime
                    raise asyncio.TimeoutError
            await proc.wait()
        except asyncio.TimeoutError:
            tail += b" timed out"
        finally:
            self._running.remove(run)
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            if flag.get("weg") or proc.returncode != 0:
                await self.hass.async_add_executor_job(shutil.rmtree, str(work), True)
        err = _mask(tail.decode(errors="replace"))
        if flag.get("weg"):
            return "weg", ""
        if proc.returncode != 0:
            return "fout", err

        ts = got + await self.hass.async_add_executor_job(_move, 0)

        def _end() -> None:
            shutil.rmtree(work, True)
            if ts and ts[-1] >= b - GAP_S:
                (d / f"{a}_{b}.ok").touch()
        await self.hass.async_add_executor_job(_end)
        if not ts:
            return "fout", err
        self._add_frames(sid, ch, ts)
        # ffmpeg eindigt ook zonder foutcode als de recorder halverwege stopt: dat mag geen stil gat worden
        return ("ok", "") if ts[-1] >= b - GAP_S else ("kort", err)
