"""Dossiers: een tijdsvenster van een of meer camera's laten bekijken via een persoonlijke link (vraag Matthias 23/12/2026).

Opzet:
- de beheerder kiest camera's, venster en reden; ophalen.py haalt de video en een foto per 2 s van de recorder;
- elke kijker heeft een eigen link (geheim deel na de #, komt dus in geen enkel serverlogboek) en een code.
  Link en code worden enkel als hash bewaard. Na de juiste code hangt de link vast aan dat toestel;
- de naam van de kijker staat in elk beeld. In een foto brandt de server hem in. Bij video kan de Pi dat niet (alles
  opnieuw coderen), daar tekent de pagina de naam. De videostukjes gaan daarom versleuteld naar de pagina: wat de browser
  binnenkrijgt is geen bruikbaar videobestand. Wie kan programmeren kan daar voorbij, het logboek toont wie wat kreeg.
  Een schermopname beletten kan niet, terugvinden wel;
Camerawet art. 9: enkel personen onder het gezag van de verantwoordelijke, met discretieplicht (bevestigen voor het
eerste beeld). Art. 6: beelden zonder bewijswaarde max. 1 maand, dus een venster gaat niet verder terug
dan 30 dagen en een dossier vervalt zodra het oudste beeld 30 dagen oud is.
De beelden staan op de schijf in .cache (niet in de back-ups) en gaan weg bij stoppen of vervallen.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import re
import secrets
import shutil
import time
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import VigiError
from .const import DOMAIN, MAX_AGE_S, TOO_OLD
from .messages import MessageError, MessageTimeout, Messenger
from .ophalen import MAX_BYTES, MIN_FREE, Ophalen, samen

_LOGGER = logging.getLogger(__name__)
MAX_CAMERA_S = 6 * 3600            # venster maal aantal camera's
BYTES_S = 475_000                  # ruime schatting per seconde beeld (video 340 kB, foto's 60 kB), om vooraf te weigeren
MAX_STUK = 5                       # videostukjes per vraag, ca. 10 s
STRIP = 30                         # kleine foto's per strook voor de kijkpagina
STRIP_W, STRIP_H, STRIP_COLS = 256, 144, 6
KEEP_CLOSED_S = 90 * 86400         # verslag (wie keek, aanduidingen) na het sluiten, zonder beelden
MAX_VIEWERS = 25
PREVIEW_S = 2 * 3600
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


def _beeld_key(v: dict) -> bytes:
    return hashlib.sha256(f"beeld {v['session']}".encode()).digest()[:16]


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


def _gb(n: float) -> str:
    return f"{n / 1e9:.1f}".replace(".", ",")


class ShareManager(Ophalen):
    def __init__(self, hass: HomeAssistant, coord, folder: Path) -> None:
        self.hass = hass
        self.coord = coord
        self.folder = folder
        self.shares: dict[str, dict] = {}
        self._init_ophalen()
        self._watch: dict[tuple[str, int], list] = {}        # laatste regel per kijker en camera: van, tot, regel
        self.messenger = Messenger(hass, coord.entry.entry_id)
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{coord.entry.entry_id}.dossiers", private=True)
        self._bad: dict[str, list[float]] = {}
        # apart bestand: een dossier verwijderen mag het register niet wissen
        self._reg_store: Store = Store(hass, 1, f"{DOMAIN}.{coord.entry.entry_id}.register", private=True)
        self.register: list[dict] = []
        self._viewed: dict[tuple[str, str], tuple[float, dict]] = {}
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
        await self.hass.async_add_executor_job(self._sweep)

    def _sweep(self) -> None:
        """Resten van dossiers die niet meer bestaan. Kijkt per map: een dossier kan net nu gemaakt worden."""
        if self.folder.exists():
            for d in self.folder.iterdir():
                s = self.shares.get(d.name)
                if not s or not self.is_open(s):
                    shutil.rmtree(d, True)

    # ---------- beheer ----------
    async def create(self, user, *, title: str, reason: str, channels: list[int], start: int, end: int,
                     hint: int | None, hours: int, viewers: list[str], contacts: list[str] = (), koppel: str | None = None) -> tuple[dict, list[dict]]:
        if not self._loaded:
            raise ShareError("Home Assistant start nog. Probeer over een minuut opnieuw.")
        if koppel and not await self.coord.koppeling.nog_open(koppel):
            raise ShareError("Deze aanvraag bestaat niet meer. Ga terug naar alle dossiers.")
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
        if (end - start) * len(chans) > MAX_CAMERA_S:
            raise ShareError("Te groot: maximaal 6 uur beeld voor alle camera's samen. Kies minder camera's of een korter venster.")
        if start < now - MAX_AGE_S:
            raise ShareError(TOO_OLD)
        if start + MAX_AGE_S - now < 3600:
            raise ShareError("Deze beelden zijn bijna 30 dagen oud en vervallen binnen het uur.")
        if not names:
            raise ShareError("Vul minstens een kijker in.")
        if len(names) > MAX_VIEWERS:
            raise ShareError(f"Maximaal {MAX_VIEWERS} kijkers per dossier.")
        await self._check_room((end - start) * len(chans))
        try:
            await self.coord.client.ensure_clock()
        except VigiError as e:
            raise ShareError(str(e)) from e
        sid = secrets.token_hex(6)
        share = {"id": sid, "title": title, "reason": reason, "start": int(start), "end": int(end),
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
        if koppel:           # pas hier, zonder wachten erna: twee beheerders tegelijk geven nooit twee dossiers
            if any(s.get("koppel") == koppel for s in self.shares.values()):
                raise ShareError("Voor deze aanvraag bestaat al een dossier.")
            share["koppel"], share["koppel_klaar"] = koppel, False
        self.shares[sid] = share
        await self._store.async_save(self._data())
        self._audit(f"dossier {sid} gemaakt")
        self.note(share["created_by"], "dossier gemaakt" + (" op aanvraag uit de planning" if koppel else ""), share)
        self._start_prep(share)
        if koppel:
            await self.coord.koppeling.gemaakt(share)
        return share, keys

    async def _check_room(self, seconds: int) -> None:
        """Vooraf weigeren als het niet past, ook rekening houdend met dossiers die nog klaargezet worden."""
        busy = sum(x["total"] - x["done"] for x in map(self.progress, self.prep) if x["state"] == "bezig") * BYTES_S
        free, used = await self.hass.async_add_executor_job(self.usage)
        need = busy + seconds * BYTES_S
        if need > free - MIN_FREE:
            raise ShareError(f"Te weinig vrije schijfruimte op Home Assistant: dit dossier vraagt tot {_gb(need)} GB en er moet {_gb(MIN_FREE)} GB vrij blijven. Nu is {_gb(free)} GB vrij.")
        if need > MAX_BYTES - used:
            raise ShareError(f"Alle dossiers samen mogen {_gb(MAX_BYTES)} GB innemen. In gebruik is {_gb(used)} GB, dit dossier vraagt tot {_gb(need)} GB. Stop eerst een ouder dossier of kies een korter venster.")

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
        if not name or any(v["name"] == name and not v.get("preview") for v in s["viewers"]):
            raise ShareError("Vul een naam in die nog niet in de lijst staat.")
        if sum(not v.get("preview") for v in s["viewers"]) >= MAX_VIEWERS:
            raise ShareError(f"Maximaal {MAX_VIEWERS} kijkers per dossier.")
        v, key = await self._new_viewer(name, c["phone"])
        s["viewers"].append(v)
        await self._store.async_save(self._data())
        return key

    async def preview(self, sid: str, user) -> dict:
        """Dezelfde pagina als een kijker, voor de beheerder zelf: zonder code en 2 uur geldig."""
        s = self.get(sid)
        if not self.is_open(s):
            raise ShareError("Dit dossier is gesloten.")
        s["viewers"] = [v for v in s["viewers"] if v.get("preview") != user.id]
        v, key = await self._new_viewer(_clean(user.name, 60) or "Beheerder")
        v.update(preview=user.id, until=int(time.time()) + PREVIEW_S)
        s["viewers"].append(v)
        self.note(v["name"], "dossier geopend zoals een kijker het ziet", s)
        await self._store.async_save(self._data())
        return {"token": key["token"]}

    async def enter_preview(self, v: dict) -> str | None:
        """De link van een voorbeeld werkt een keer, in de browser die hem opent."""
        if not v.get("preview") or v["session"] or time.time() > v["until"]:
            return None
        secret = secrets.token_urlsafe(24)
        v["session"] = _h(secret)
        await self._store.async_save(self._data())
        return secret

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
        except MessageTimeout as e:
            v["sent"] = int(time.time())       # kwam het toch aan, dan moet de kijker zijn code kunnen vragen
            self._log(v, "link verstuurd via WhatsApp, zonder bevestiging")
            raise ShareError(f"{v['name']}: {e}") from e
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
        if v["locked"] > now:              # een code van 10 minuten heeft geen zin als wachten langer duurt
            raise ShareError(self._wachttijd(v))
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

    async def _klaargezet(self, s: dict) -> None:
        """Pas nu zijn er beelden: de planning toont "Klaar om te bekijken" (melding 24/12/2026: dat kwam ook zonder beelden)."""
        if not s.get("koppel") or s.get("koppel_klaar", True) or s["state"] != "open":     # zonder veld: voor 0.12.2 gemaakt en al gemeld
            return
        s["koppel_klaar"] = True
        try:
            await self.coord.koppeling.stand(s, "klaar")
            await self._store.async_save(self._data())
        except Exception:  # noqa: BLE001  de planning mag een dossier met beelden nooit op Probleem zetten
            _LOGGER.exception("Stand van dossier %s klaarzetten voor de planning lukt niet", s["id"])

    async def close(self, sid: str, state: str = "gestopt", who: str = "automatisch") -> None:
        s = self.get(sid)
        if s["state"] == "open":
            s["state"], s["closed"] = state, int(time.time())
            for v in s["viewers"]:
                v["session"] = v["phone"] = None       # het nummer is niet meer nodig
            self._audit(f"dossier {sid} {state}, beelden gewist")
            self.note(who, f"dossier {state}, foto's gewist", s)
            if s.get("koppel") and not s.get("koppel_klaar", True):
                # nooit beelden gehad en dus niets gemeld: de aanvraag komt terug, voor andere uren of camera's
                s.pop("koppel")
                self.coord.koppeling.terug()
                self.note(who, "aanvraag uit de planning staat terug open", s)
            await self._store.async_save(self._data())     # eerst dicht en bewaard, wat hierna misloopt opent niets opnieuw
            if s.get("koppel") and not s.get("koppel_weg"):
                try:
                    await self.coord.koppeling.stand(s, "gesloten")
                except Exception:  # noqa: BLE001  de planning mag het wissen van de beelden nooit tegenhouden
                    _LOGGER.exception("Stand van dossier %s klaarzetten voor de planning lukt niet", sid)
        await self._stop_prep(sid)
        self._vergeet(sid)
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
        return {**{k: v for k, v in s.items() if k not in ("viewers", "koppel")}, "gekoppeld": bool(s.get("koppel")), "channels": self._channels(s), "open": self.is_open(s),
                "viewers": [{**{k: x for k, x in v.items() if k not in hide}, "device": bool(v.get("session")), "wa": bool(v.get("phone"))}
                            for v in s["viewers"] if not v.get("preview")],
                "prep": self.progress(s["id"])}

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
        """Logboek van HA, dat elke gebruiker kan lezen: enkel het nummer. Titel en namen staan in het register."""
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
                if secrets.compare_digest(v["token"], th) and not v["revoked"] and time.time() < v.get("until", 9e12):
                    return s, v
        return None

    def bad_token(self, ip: str | None) -> None:
        self._bad.setdefault(ip or "", []).append(time.time())
        self._bad[ip or ""] = self._bad[ip or ""][-40:]

    @staticmethod
    def _wachttijd(v: dict) -> str:
        n = int(max(0, v["locked"] - time.time()) // 60) + 1
        return f"Te veel foute codes. Probeer opnieuw over {n} {'minuut' if n == 1 else 'minuten'}."

    async def unlock(self, s: dict, v: dict, code: str) -> str:
        """Code nakijken. Geeft het geheim voor de cookie; de link hangt dan vast aan dit toestel."""
        now = time.time()
        if v["fails_total"] >= TRIES_TOTAL:
            raise ShareError("Te veel foute codes. Vraag een nieuwe link.")
        if v["locked"] > now:
            raise ShareError(self._wachttijd(v))
        # eerst tellen, dan rekenen: gelijktijdige pogingen komen anders samen voorbij de grens
        v["fails"] += 1
        v["fails_total"] += 1
        if v["fails"] >= TRIES:
            v["locked"], v["fails"] = now + LOCK_S, 0
        salt = v["salt"]
        got = await self.hass.async_add_executor_job(_code_h, re.sub(r"\D", "", str(code))[:6], salt)
        if v["salt"] != salt or v["revoked"] or not secrets.compare_digest(got, v["code"]):
            self._log(v, "foute code")
            if v["fails_total"] >= TRIES_TOTAL:
                raise ShareError("Te veel foute codes. Vraag een nieuwe link.")
            if v["locked"] > time.time():
                raise ShareError(self._wachttijd(v))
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
        self._audit(f"dossier {s['id']} geopend door een kijker")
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
        sid = s["id"]
        fr = self.frames.get(sid, {})

        def rel(stukken, gat: int) -> list[list[int]]:
            return [[round(a / 1000 - s["start"], 1), round(b / 1000 - s["start"], 1)] for a, b in samen(stukken, gat)]
        return {**base, "start": s["start"], "end": s["end"], "hint": v.get("hint") or s["hint"], "unsure": bool(s.get("unsure")), "prep": self.progress(sid),
                "sleutel": _beeld_key(v).hex(), "merk": self._marks(v, 0)[0].split("\n")[1], "preview": bool(v.get("preview")),
                "channels": [{**c, "frames": [t - s["start"] for t in fr.get(c["channel"], [])],
                              # wat er opgenomen is, en wat al binnen is en dus ook versneld kan
                              "opname": rel([(a * 1000, b * 1000) for a, b in self.parts.get(sid, {}).get(c["channel"], [])], 0),
                              "klaar": rel([(a, a + d) for a, d in self.video.get(sid, {}).get(c["channel"], [])], 3000)}
                             for c in self._channels(s)],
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

    async def beeld(self, s: dict, v: dict, ch: int, ms: int, n: int) -> dict:
        """Doorlopend beeld vanaf dit tijdstip, versleuteld voor deze kijker."""
        if ch not in [c["channel"] for c in s["channels"]] or not s["start"] * 1000 <= ms <= s["end"] * 1000:
            raise ShareError("Dit tijdstip valt buiten het dossier.")
        r = await self.stukken(s, v["id"], ch, ms, min(MAX_STUK, max(1, n)))
        if not r.get("stukken"):
            return r
        van, tot = r["stukken"][0][0], sum(r["stukken"][-1])
        try:
            r["lengtes"], r["data"] = await self.hass.async_add_executor_job(self._versleutel, s["id"], ch, r["stukken"], _beeld_key(v))
        except OSError:
            return {"wacht": True}
        self._bekeken(s, v, ch, van, tot)
        return r

    def _versleutel(self, sid: str, ch: int, stukken: list, key: bytes) -> tuple[list[int], bytes]:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes  # noqa: PLC0415
        delen, iv = self.lees(sid, ch, stukken), secrets.token_bytes(12) + bytes(4)
        enc = Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()
        return [len(d) for d in delen], iv + enc.update(b"".join(delen)) + enc.finalize()

    @callback
    def _bekeken(self, s: dict, v: dict, ch: int, van: int, tot: int) -> None:
        """Een regel in het logboek per doorlopend stuk, die meegroeit met het kijken."""
        w = self._watch.get((v["id"], ch))
        if w and w[0] - 5000 <= van <= w[1] + 5000 and any(x is w[2] for x in v["log"]):
            w[1] = max(w[1], tot)
        else:
            self._log(v, "")
            w = self._watch[(v["id"], ch)] = [van, tot, v["log"][-1]]
        t = [dt_util.as_local(dt_util.utc_from_timestamp(x / 1000)) for x in w[:2]]
        cam = next(c["name"] for c in self._channels(s) if c["channel"] == ch)
        w[2][1] = f"video bekeken: {cam} {t[0]:%d/%m %H:%M:%S} tot {t[1]:%H:%M:%S}"
        self._save()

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
