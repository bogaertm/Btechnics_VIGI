"""Btechnics VIGI: TP-Link VIGI NVR in Home Assistant (live beeld, opnames, status)."""
from __future__ import annotations

import logging
import re
import tempfile
from datetime import timedelta
from pathlib import Path

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import VigiAuthError, VigiClient, VigiError
from .clips import ClipManager
from .clock import VALID_S, ReplayClock
from .const import CONF_CAMERA_ENTITIES, CONF_EVENTS, DOMAIN, SCAN_INTERVAL_S
from .events import SIGNAL, EventHub
from .koppeling import Koppeling
from .replay import LiveManager, ReplayManager
from .shares import ShareManager
from .stroom import FastStreams
from .views import SnapshotCache, async_register_views
from .websocket import async_register_ws

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.CAMERA, Platform.BINARY_SENSOR]
CARDS_URL = "/btechnics_vigi_static"
CLIPS_BASE = Path(tempfile.gettempdir()) / "btechnics_vigi_clips"
# Dossiers op de schijf: /tmp is bij Home Assistant OS werkgeheugen (gemeten 23/12/2026: 2 GB) en leeg na een herstart.
# .cache staat op de lijst die HA en de Supervisor overslaan bij een back-up.
SHARES_DIR = ".cache/btechnics_vigi_dossiers"
CARDS_FILE = "btechnics-vigi-card.js"
_CARDS_KEY = f"{DOMAIN}_cards"
_NAME_RE = re.compile(r"[\x00-\x1f<>]")


async def _async_register_cards(hass: HomeAssistant) -> None:
    """Dashboardkaart automatisch beschikbaar maken (zelfde werkwijze als Btechnics VTO)."""
    if hass.data.get(_CARDS_KEY) or getattr(hass, "http", None) is None or "frontend" not in hass.config.components:
        return
    hass.data[_CARDS_KEY] = True
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    version = (await async_get_integration(hass, DOMAIN)).version
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARDS_URL, str(Path(__file__).parent / "frontend"), False)])
    add_extra_js_url(hass, f"{CARDS_URL}/{CARDS_FILE}?v={version}")

    async def _at_start(_hass):
        await _async_ensure_resource(hass, version)

    async_at_started(hass, _at_start)


async def _async_ensure_resource(hass: HomeAssistant, version: str) -> None:
    try:
        resources = getattr(hass.data.get("lovelace"), "resources", None)
        if resources is None or not hasattr(resources, "async_create_item"):
            return
        if not getattr(resources, "loaded", False):
            await resources.async_load()
            resources.loaded = True
        base = f"{CARDS_URL}/{CARDS_FILE}"
        url = f"{base}?v={version}"
        mine = [r for r in resources.async_items() if str(r.get("url", "")).split("?")[0] == base]
        if not mine:
            await resources.async_create_item({"res_type": "module", "url": url})
        elif mine[0].get("url") != url:
            await resources.async_update_item(mine[0]["id"], {"res_type": "module", "url": url})
        for extra in mine[1:]:
            await resources.async_delete_item(extra["id"])
    except Exception:  # noqa: BLE001  de kaart komt dan nog via de HTML
        _LOGGER.exception("Dashboardresource registreren mislukt")


class VigiCoordinator(DataUpdateCoordinator[list[dict]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: VigiClient) -> None:
        super().__init__(hass, _LOGGER, name=f"{DOMAIN} {entry.data[CONF_HOST]}",
                         update_interval=timedelta(seconds=SCAN_INTERVAL_S), config_entry=entry)
        self.client = client
        self.entry = entry
        self.clock = client.clock = ReplayClock(client, lambda: [d["channel"] for d in self.data or [] if d.get("online", True)], self._clock_changed)
        self.replay = ReplayManager(hass, client)
        # tijdelijke map in de container, NIET in /config: alles in /config gaat mee in elke back-up
        # (31/10/2026: volledige back-up 497 MB in plaats van ca. 120 MB door de opnamebestanden)
        self.clips = ClipManager(hass, client, CLIPS_BASE / entry.entry_id,
                                 streams=lambda: self.replay.count + self.fast.replays)
        self.fast = FastStreams(self.clips._binary, self.clips._slots.poke)  # noqa: SLF001
        self.snapshots = SnapshotCache(client)
        self.live = LiveManager(hass, client)
        self.events = EventHub(hass, self)
        self.koppeling = Koppeling(hass, self)
        self.shares = ShareManager(hass, self, Path(hass.config.path(SHARES_DIR)) / entry.entry_id)
        self.clips._slots.on_pressure = self.shares.pressure  # noqa: SLF001
        self.events_enabled = entry.options.get(CONF_EVENTS, True)
        # eigen cameranamen per kanaal (vraag Matthias 23/12/2026): de recorder geeft vaak enkel het model door.
        # Het kanaal blijft overal de vaste verwijzing, de naam is enkel om te tonen.
        self.names: dict[int, str] = {}
        self._names_store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.namen")

    def _clock_changed(self, wrong: str | None) -> None:
        nid = f"{DOMAIN}_{self.entry.entry_id}_uur"
        if wrong:
            _LOGGER.error("%s", wrong)
            persistent_notification.async_create(self.hass, wrong, "Btechnics VIGI: het uur van de recorder klopt niet", nid)
        else:
            persistent_notification.async_dismiss(self.hass, nid)

    async def async_check_clock(self, _now=None) -> None:
        """Op de achtergrond, zodat wie een opname opent er niet op moet wachten."""
        try:
            await self.client.ensure_clock()
        except VigiError as e:
            _LOGGER.debug("Controle van het uur: %s", e)

    async def async_load_names(self) -> None:
        self.names = {int(k): v for k, v in ((await self._names_store.async_load()) or {}).get("names", {}).items()}

    def _named(self, devices: list[dict]) -> list[dict]:
        out = []
        for d in devices:
            model = d.get("model") or d["name"]
            out.append({**d, "model": model, "name": self.names.get(d["channel"]) or model})
        return out

    async def async_set_names(self, names: dict[int, str]) -> None:
        """Namen bewaren en meteen overal tonen; een lege naam brengt de naam van de recorder terug."""
        new = dict(self.names)
        for ch, txt in names.items():
            if not self.channel(ch):
                raise ValueError(f"Kanaal {ch} bestaat niet.")
            txt = " ".join(_NAME_RE.sub(" ", txt).split())[:40]
            new.pop(ch, None)
            if txt:
                new[ch] = txt
        seen = [n.casefold() for n in new.values()]
        if len(set(seen)) < len(seen):
            raise ValueError("Geef elke camera een andere naam.")
        self.names = new
        await self._names_store.async_save({"names": {str(k): v for k, v in sorted(new.items())}})
        self.data = self._named(self.data or [])
        self.async_update_listeners()
        async_dispatcher_send(self.hass, SIGNAL.format(self.entry.entry_id))     # ook de sensoren van de meldingen

    async def _async_update_data(self) -> list[dict]:
        try:
            return self._named(await self.client.devices())
        except VigiAuthError as e:
            # Audit 30/10/2026: na een wachtwoordwijziging bleef HA elke minuut aanmelden (risico: account geblokkeerd)
            raise ConfigEntryAuthFailed(str(e)) from e
        except VigiError as e:
            raise UpdateFailed(str(e)) from e

    def channel(self, ch: int) -> dict | None:
        return next((d for d in self.data or [] if d["channel"] == ch), None)


def _drop_old_clips(base: Path) -> None:
    """Oude map /config/btechnics_vigi_clips (tot v0.5.1) volledig weg: ze ging mee in elke back-up."""
    import shutil  # noqa: PLC0415
    if base.exists():
        shutil.rmtree(base, True)


def _platforms(entry: ConfigEntry) -> list[Platform]:
    # Camera-entiteiten enkel als gekozen (Audit 30/10/2026: camera.record en camera.snapshot zijn ook voor
    # gewone gebruikers bruikbaar en kunnen beelden naar /config/www schrijven, publiek via /local).
    return PLATFORMS if entry.options.get(CONF_CAMERA_ENTITIES, False) else [Platform.BINARY_SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    session = async_get_clientsession(hass, verify_ssl=False)
    client = VigiClient(session, entry.data[CONF_HOST], entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    coord = VigiCoordinator(hass, entry, client)
    await coord.async_load_names()
    await coord.async_config_entry_first_refresh()
    await hass.async_add_executor_job(_drop_old_clips, Path(hass.config.path("btechnics_vigi_clips")))
    await coord.events.async_load()
    await coord.koppeling.async_load()     # voor de dossiers: een vervallen dossier geeft meteen zijn stand door
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coord
    async def _shares(_hass=None):
        # pas als HA draait: het klaarzetten van foto's mag het opstarten van de Pi niet vertragen
        if hass.data.get(DOMAIN, {}).get(entry.entry_id) is coord:
            await coord.async_check_clock()
            await coord.shares.async_load()
            coord.koppeling.start()
    async_at_started(hass, _shares)
    entry.async_on_unload(async_track_time_interval(hass, coord.async_check_clock, timedelta(seconds=VALID_S / 2)))
    async_register_ws(hass)
    async_register_views(hass)
    await _async_register_cards(hass)
    if not entry.options.get(CONF_CAMERA_ENTITIES, False):
        reg = er.async_get(hass)
        for ent in er.async_entries_for_config_entry(reg, entry.entry_id):
            if ent.domain == "camera":
                reg.async_remove(ent.entity_id)
    # bijhouden wat geladen is: bij unload na een optiewijziging zijn de opties al nieuw (review 30/10/2026)
    coord.platforms = _platforms(entry)
    await hass.config_entries.async_forward_entry_setups(entry, coord.platforms)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    # meldingen: event server op de recorder instellen (of weghalen) zodra HA draait, het IP van HA is dan gekend
    async def _sync(_hass=None):
        await coord.events.async_sync(coord.events_enabled)
    async_at_started(hass, _sync)
    return True


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coord0 = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    ok = await hass.config_entries.async_unload_platforms(entry, getattr(coord0, "platforms", None) or _platforms(entry))
    if ok:
        coord: VigiCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        coord.koppeling.stop()
        await coord.replay.stop_all()
        await coord.fast.stop_all()
        await coord.live.stop_all()
        await coord.shares.stop_all()
        await coord.clips.stop_all()
        await coord.events.async_save_now()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Integratie verwijderd: geen beelden achterlaten op de schijf."""
    import shutil  # noqa: PLC0415
    await hass.async_add_executor_job(shutil.rmtree, str(Path(hass.config.path(SHARES_DIR)) / entry.entry_id), True)
