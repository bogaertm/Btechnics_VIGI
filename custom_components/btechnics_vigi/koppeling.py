"""Koppeling met een planning die om een dossier kan vragen (akkoord Matthias 24/12/2026).

Home Assistant neemt altijd zelf contact op, nooit omgekeerd: er komt geen extra toegang van buitenaf bij.
- Ophalen (GET): open aanvragen, elk met een willekeurig koppelnummer, de dag, de code van de plek en het deel van de
  shift. Enkel wanneer een beheerder het tabblad Dossiers opent. Er komt nooit een naam, tekst of contact mee, en wat er
  toch bij zou zitten wordt niet overgenomen.
- Doorgeven (POST): koppelnummer, dossiernummer, stand en tijdstip. Nooit beelden, titel, reden of namen.
  De laatste stand per aanvraag staat in een wachtrij op de schijf en gaat opnieuw tot ze aangekomen is.
Het geheim staat in de opties van de integratie en komt in geen enkel logboek of antwoord.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime, timedelta, timezone

import aiohttp
from yarl import URL

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import CONF_KOPPEL_TOKEN, CONF_KOPPEL_URL, DOMAIN

_LOGGER = logging.getLogger(__name__)
PAD = "/api/koppeling/camera"
TIMEOUT_S = 15
CACHE_S = 15                       # het tabblad vernieuwt om de 10 s, de planning hoeft dat niet te merken
MAX_AANVRAGEN = 50
WACHT_S, WACHT_MAX_S = 60, 3600    # na een mislukte poging, telkens dubbel zo lang
OPGEVEN_S = 90 * 86400             # zo lang bewaart de planning een gesloten koppeling
MIN_TOKEN = 24
_KOPPEL_RE = re.compile(r"[0-9a-f]{32}")
_DAG_RE = re.compile(r"\d{4}-\d\d-\d\d")
_PLEK_RE = re.compile(r"[a-z0-9-]{1,40}")
_CTRL_RE = re.compile(r"[\x00-\x1f<>]")


class KoppelError(Exception):
    """Fout met een boodschap voor de gebruiker; code is de sleutel voor het instelscherm."""

    def __init__(self, code: str, tekst: str, status: int = 0) -> None:
        super().__init__(tekst)
        self.code, self.status = code, status


def adres(txt: str) -> str:
    """Adres van de planning als https://host. Enkel https, want het geheim gaat mee."""
    raw = str(txt or "").strip()
    try:
        u = URL(raw if "://" in raw else f"https://{raw}")
        if u.scheme != "https" or not u.host or u.user or u.password:
            raise ValueError
        return str(u.origin())
    except ValueError as e:
        raise KoppelError("koppel_adres", "Dit is geen geldig https-adres.") from e


async def vraag(hass: HomeAssistant, basis: str, token: str, body: dict | None = None) -> dict:
    """Een GET of POST naar de planning. Volgt geen doorverwijzing: het geheim gaat enkel naar het ingestelde adres."""
    s = async_get_clientsession(hass)
    try:
        async with s.request("POST" if body else "GET", basis + PAD, json=body, headers={"X-Koppel-Token": token},
                             allow_redirects=False, timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as r:
            if r.status == 200:
                d = await r.json(content_type=None)
                if isinstance(d, dict) and d.get("ok"):
                    return d
                raise KoppelError("koppel_bereik", "De planning gaf een onverwacht antwoord.")
            if r.status == 401:
                raise KoppelError("koppel_geheim", "De planning weigert het geheim van de koppeling.", 401)
            if r.status == 503:
                raise KoppelError("koppel_uit", "De koppeling staat in de planning nog niet aan.", 503)
            raise KoppelError("koppel_bereik", f"De planning antwoordt met fout {r.status}.", r.status)
    except (aiohttp.ClientError, TimeoutError, ValueError) as e:
        raise KoppelError("koppel_bereik", "De planning is nu niet bereikbaar.") from e


class Koppeling:
    def __init__(self, hass: HomeAssistant, coord) -> None:
        self.hass, self.coord = hass, coord
        o = coord.entry.options
        self.basis, self._token = o.get(CONF_KOPPEL_URL) or "", o.get(CONF_KOPPEL_TOKEN) or ""
        self.aanvragen: dict[str, dict] = {}
        self.fout: str | None = None           # ophalen
        self.fout_stand: str | None = None     # doorgeven
        self._gehaald = 0.0
        self._haal_slot, self._stuur_slot = asyncio.Lock(), asyncio.Lock()
        self.uit: dict[str, dict] = {}         # koppelnummer: laatste stand die nog moet aankomen
        self.cameras: dict[str, list[int]] = {}    # laatst gekozen camera's per plek, als voorstel
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{coord.entry.entry_id}.koppeling", private=True)
        self._unsub = None

    @property
    def aan(self) -> bool:
        return bool(self.basis and self._token)

    async def async_load(self) -> None:
        d = await self._store.async_load() or {}
        self.uit, self.cameras = d.get("uit", {}), d.get("cameras", {})

    @callback
    def start(self) -> None:
        self._unsub = async_track_time_interval(self.hass, self._tik, timedelta(seconds=WACHT_S))

    @callback
    def stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    async def _bewaar(self) -> None:
        await self._store.async_save({"uit": self.uit, "cameras": self.cameras})

    # ---------- aanvragen ophalen ----------
    async def lijst(self) -> list[dict]:
        """Open aanvragen zonder dossier. Is de planning onbereikbaar, dan de laatst gekende met de fout erbij."""
        if not self.aan:
            return []
        async with self._haal_slot:
            if time.monotonic() - self._gehaald > CACHE_S or not self._gehaald:
                try:
                    d = await vraag(self.hass, self.basis, self._token)
                    self.aanvragen = {a["koppel"]: a for a in map(self._lees, (d.get("koppelingen") or [])[:MAX_AANVRAGEN]) if a}
                    self.fout = None
                except KoppelError as e:
                    self.fout = str(e)
                self._gehaald = time.monotonic()
        bezet = {s.get("koppel") for s in self.coord.shares.shares.values()} | set(self.uit)
        return [{**a, "channels": [c for c in self.cameras.get(a["plek"], []) if self.coord.channel(c)]}
                for a in self.aanvragen.values() if a["koppel"] not in bezet]

    async def nog_open(self, koppel: str) -> bool:
        """Vlak voor het maken: vers nakijken, want de aanvraag kan intussen weggehaald zijn, of Home Assistant herstart.
        Is de planning onbereikbaar, dan geldt de laatst gekende lijst."""
        self._gehaald = 0.0
        await self.lijst()
        return koppel in self.aanvragen

    @staticmethod
    def _lees(r) -> dict | None:
        if not isinstance(r, dict):
            return None
        koppel, dag, plek = str(r.get("koppel") or ""), str(r.get("dag") or ""), str(r.get("plek") or "")
        if not _KOPPEL_RE.fullmatch(koppel) or not _DAG_RE.fullmatch(dag):
            return None
        return {"koppel": koppel, "dag": dag, "plek": plek if _PLEK_RE.fullmatch(plek) else "",
                "moment": _CTRL_RE.sub(" ", str(r.get("moment") or "")).strip()[:40]}

    # ---------- stand doorgeven ----------
    async def gemaakt(self, s: dict) -> None:
        a = self.aanvragen.pop(s["koppel"], None)
        if a and a["plek"]:
            self.cameras[a["plek"]] = [c["channel"] for c in s["channels"]]
            await self._bewaar()

    @callback
    def terug(self) -> None:
        """Een aanvraag kwam vrij zonder beelden: de volgende keer meteen opnieuw ophalen."""
        self._gehaald = 0.0

    async def stand(self, s: dict, stand: str) -> None:
        """Eerst bewaren, dan versturen: ook na een herstart of een storing komt de stand aan."""
        self.uit[s["koppel"]] = {"dossier": s["id"], "stand": stand, "op": time.time(), "keer": 0, "na": 0}
        await self._bewaar()
        self.coord.entry.async_create_background_task(self.hass, self._tik(), f"{DOMAIN} koppeling")

    async def _tik(self, _now=None) -> None:
        if not self.uit or not self.aan:
            return
        async with self._stuur_slot:
            for koppel, w in list(self.uit.items()):
                if w["na"] > time.time() or self.uit.get(koppel) is not w:
                    continue
                klaar = await self._stuur(koppel, w)
                if klaar and self.uit.get(koppel) is w:     # intussen kan er een nieuwere stand staan
                    self.uit.pop(koppel)
                await self._bewaar()
            if not any(w["keer"] for w in self.uit.values()):
                self.fout_stand = None

    async def _stuur(self, koppel: str, w: dict) -> bool:
        op = datetime.fromtimestamp(w["op"], timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        try:
            await vraag(self.hass, self.basis, self._token, {"koppel": koppel, "dossier": w["dossier"], "stand": w["stand"], "op": op})
            return True
        except KoppelError as e:
            if e.status in (404, 409):       # weggehaald in de planning, of er hoort al een ander dossier bij
                _LOGGER.info("Koppeling van dossier %s vervalt: %s", w["dossier"], "bestaat niet meer" if e.status == 404 else "ander dossier")
                s = self.coord.shares.shares.get(w["dossier"])
                if s:
                    s["koppel_weg"] = True
                    self.coord.shares._save()  # noqa: SLF001
                return True
            self.fout_stand = str(e)
            w["keer"] += 1
            w["na"] = time.time() + min(WACHT_MAX_S, WACHT_S * 2 ** min(w["keer"] - 1, 10)) - 5
            if w["keer"] == 1:
                _LOGGER.warning("Stand van dossier %s doorgeven lukt niet, Home Assistant blijft proberen: %s", w["dossier"], e)
            return time.time() - w["op"] > OPGEVEN_S
