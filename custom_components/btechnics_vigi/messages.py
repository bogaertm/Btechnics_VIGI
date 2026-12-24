"""Kijkerslijst en berichten voor de dossiers (vraag Matthias 23/12/2026).

De beheerder houdt een vaste lijst bij met naam en gsm-nummer. De persoonlijke link gaat via de WhatsApp Gateway die al
in Home Assistant draait (dienst whatsapp.send_message). De code gaat niet mee: de kijker vraagt hem zelf op bij het
openen, hij komt dan op het nummer uit de lijst en werkt 10 minuten. Een doorgestuurde link is dus waardeloos.
Zonder gateway blijft kopiëren van link en code gewoon werken.
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
SERVICE = ("whatsapp", "send_message")
SEND_TIMEOUT_S = 30
MAX_CONTACTS = 100
_CTRL_RE = re.compile(r"[\x00-\x1f<>]")


class MessageError(Exception):
    """Fout met een boodschap voor de gebruiker, zonder nummer of inhoud van het bericht."""


class MessageTimeout(MessageError):
    """Geen antwoord op tijd: het bericht kan wel aangekomen zijn."""


def phone_number(txt: str) -> str:
    """Gsm-nummer met landcode en enkel cijfers, zoals de gateway het vraagt. 0492 12 34 56 wordt 32492123456."""
    raw = str(txt or "").strip()
    d = re.sub(r"\D", "", raw)
    if re.search(r"[^\d\s+()./-]", raw):
        d = ""
    elif raw.startswith("+"):
        d = re.sub(r"^320", "32", d)              # +32 (0)492 ...
    elif d.startswith("00"):
        d = d[2:]
    elif d.startswith("0"):
        d = "32" + d[1:]
    ok = re.fullmatch(r"324\d{8}", d) if d.startswith("32") else re.fullmatch(r"[1-9]\d{8,14}", d)
    if not ok:
        raise MessageError("Dit is geen geldig gsm-nummer. Voorbeeld: 0470 12 34 56, of +31 6 12345678 voor een buitenlands nummer.")
    return d


class Messenger:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self.hass = hass
        self.contacts: list[dict] = []
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry_id}.kijkers", private=True)

    async def async_load(self) -> None:
        self.contacts = ((await self._store.async_load()) or {}).get("contacts", [])

    async def _save(self) -> None:
        await self._store.async_save({"contacts": self.contacts})

    def get(self, cid: str) -> dict:
        c = next((c for c in self.contacts if c["id"] == cid), None)
        if not c:
            raise MessageError("Deze kijker staat niet meer in de lijst.")
        return c

    async def async_set(self, name: str, phone: str, cid: str | None = None) -> None:
        name = " ".join(_CTRL_RE.sub(" ", str(name or "")).split())[:60]
        if not name:
            raise MessageError("Vul een naam in.")
        phone = phone_number(phone)
        rest = [c for c in self.contacts if c["id"] != cid]
        if cid and len(rest) == len(self.contacts):
            raise MessageError("Deze kijker staat niet meer in de lijst.")
        if any(c["name"].casefold() == name.casefold() for c in rest):
            raise MessageError("Deze naam staat al in de lijst.")
        if any(c["phone"] == phone for c in rest):
            raise MessageError("Dit nummer staat al in de lijst.")
        if len(rest) >= MAX_CONTACTS:
            raise MessageError(f"Maximaal {MAX_CONTACTS} kijkers in de lijst.")
        self.contacts = sorted([*rest, {"id": cid or secrets.token_hex(5), "name": name, "phone": phone}], key=lambda c: c["name"].casefold())
        await self._save()

    async def async_delete(self, cid: str) -> None:
        self.contacts = [c for c in self.contacts if c["id"] != cid]
        await self._save()

    @property
    def ready(self) -> bool:
        return self.hass.services.has_service(*SERVICE)

    async def async_send(self, phone: str, text: str) -> None:
        if not self.ready:
            raise MessageError("WhatsApp is niet beschikbaar in Home Assistant.")
        try:
            async with asyncio.timeout(SEND_TIMEOUT_S):
                await self.hass.services.async_call(*SERVICE, {"target": phone, "message": text}, blocking=True)
        except TimeoutError:
            raise MessageTimeout("WhatsApp antwoordt niet. Kijk na of het bericht aankwam voor je opnieuw verstuurt.") from None
        except Exception as e:  # noqa: BLE001  de gateway bepaalt zelf welke fouten er komen
            # het nummer, de link en de code horen niet in het logboek
            _LOGGER.warning("WhatsApp versturen mislukt (%s)", type(e).__name__)
            raise MessageError("WhatsApp kon het bericht niet versturen.") from None
