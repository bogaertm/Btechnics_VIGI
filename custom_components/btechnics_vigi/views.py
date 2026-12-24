"""HTTP-adressen voor de kaart, enkel voor beheerders (camerawet, keuze Matthias 30/10/2026).

- /api/btechnics_vigi/snapshot/{entry_id}/{channel}: beeld van nu, gedeeld door alle kijkers (2,5 s bewaard),
  zodat 3 kijkers niet 3 keer de recorder belasten (audit 30/10/2026).
- /api/btechnics_vigi/clip/{clip_id}: binnengehaalde opname als mp4, met Range (spoelen). ?download=1 geeft
  een bestand en een regel in het logboek van HA (wie, welke camera, welk tijdstip).
- /api/btechnics_vigi/kijk: pagina voor de kijkers van een dossier, zonder HA-login (persoonlijke link en code, shares.py).
De kaart gebruikt fetchWithAuth (beelden) of auth/sign_path (video en download).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
import time
from http import HTTPStatus
from pathlib import Path

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .api import VigiClient, VigiError
from .clips import clip_filename, file_exists
from .const import DOMAIN, LIVE_STREAM, MAX_REPLAY_S
from .shares import ShareError
from .stroom import Busy

_LOGGER = logging.getLogger(__name__)
_KEY = f"{DOMAIN}_views"
SNAP_TTL = 2.5


class SnapshotCache:
    def __init__(self, client: VigiClient) -> None:
        self.client = client
        self._data: dict[int, tuple[float, bytes]] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    async def get(self, channel: int) -> bytes:
        lock = self._locks.setdefault(channel, asyncio.Lock())
        async with lock:
            hit = self._data.get(channel)
            if hit and time.monotonic() - hit[0] < SNAP_TTL:
                return hit[1]
            img = await self.client.snapshot(channel)
            self._data[channel] = (time.monotonic(), img)
            return img


def _coords(hass: HomeAssistant):
    return hass.data.get(DOMAIN, {})


def _admin(request) -> bool:
    """Superadmin (HA-beheerder) of de rol Admin (rollen uit Btechnics IOT)."""
    from . import roles  # noqa: PLC0415
    return roles.is_admin(request.app["hass"], request.get("hass_user"))


class SnapshotView(HomeAssistantView):
    url = "/api/btechnics_vigi/snapshot/{entry_id}/{channel}"
    name = "api:btechnics_vigi:snapshot"
    requires_auth = True

    async def get(self, request, entry_id: str, channel: str):
        if not _admin(request):
            return web.Response(status=HTTPStatus.FORBIDDEN)
        coord = _coords(request.app["hass"]).get(entry_id)
        if not coord or not channel.isdigit():
            return web.Response(status=HTTPStatus.NOT_FOUND)
        try:
            img = await coord.snapshots.get(int(channel))
        except VigiError:
            return web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE)
        return web.Response(body=img, content_type="image/jpeg", headers={"Cache-Control": "no-store"})


class StreamView(HomeAssistantView):
    """Livebeeld, of met start en end een opname, als doorlopende mp4 (stroom.py)."""
    url = "/api/btechnics_vigi/stroom/{entry_id}/{channel}"
    name = "api:btechnics_vigi:stroom"
    requires_auth = True

    async def get(self, request, entry_id: str, channel: str):
        if not _admin(request):
            return web.Response(status=HTTPStatus.FORBIDDEN)
        hass = request.app["hass"]
        coord = _coords(hass).get(entry_id)
        ch = coord.channel(int(channel)) if coord and channel.isdigit() else None
        if not ch:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        start, end = request.query.get("start", ""), request.query.get("end", "")
        user, replay = request["hass_user"], bool(start)
        if replay and not (start.isdigit() and end.isdigit() and 0 < int(end) - int(start) <= MAX_REPLAY_S):
            return web.Response(status=HTTPStatus.BAD_REQUEST)
        try:
            if replay:
                await coord.client.ensure_clock()
                src, dur = coord.client.replay_url(ch["channel"], int(start), int(end)), int(end) - int(start)
            else:
                src, dur = coord.client.live_url(ch["channel"], LIVE_STREAM), None
            return await coord.fast.serve(request, src, dur, user.id, replay)
        except Busy:
            return web.Response(status=HTTPStatus.TOO_MANY_REQUESTS)
        except (VigiError, ConnectionError, TimeoutError) as e:
            _LOGGER.debug("Stroom kanaal %s: %s", channel, e)
            return web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE)


class ClipView(HomeAssistantView):
    url = "/api/btechnics_vigi/clip/{clip_id}"
    name = "api:btechnics_vigi:clip"
    requires_auth = True

    async def get(self, request, clip_id: str):
        if not _admin(request):
            return web.Response(status=HTTPStatus.FORBIDDEN)
        hass = request.app["hass"]
        clip = None
        for coord in _coords(hass).values():
            clip = coord.clips.clips.get(clip_id)
            if clip:
                break
        if not clip or clip.state != "ready" or not await hass.async_add_executor_job(file_exists, clip.path):
            return web.Response(status=HTTPStatus.NOT_FOUND)
        headers = {"Cache-Control": "private, max-age=3600"}
        user = request["hass_user"]
        clip.used = time.time()
        if request.query.get("download"):
            fname = clip_filename(clip, dt_util.get_default_time_zone())
            headers["Content-Disposition"] = f'attachment; filename="{fname}"'
            _log_download(hass, user, clip)
        elif user.id not in clip.viewers:
            # ook bekijken komt in het logboek (review: de browser kan het afgespeelde bestand ook bewaren)
            clip.viewers.add(user.id)
            _log_download(hass, user, clip, "bekeken")
        return web.FileResponse(clip.path, headers=headers)


class EventPushView(HomeAssistantView):
    """Meldingen van de recorder (geen HA-login mogelijk): geheime sleutel in het adres en enkel het IP van de
    recorder. Bron: VIGI NVR OpenAPI v1.2 hoofdstuk 2.1.1 en 3."""
    url = "/api/btechnics_vigi/event/{token}"
    name = "api:btechnics_vigi:event"
    requires_auth = False

    async def post(self, request, token: str):
        from .events import parse_payload  # noqa: PLC0415
        hass = request.app["hass"]
        hub = next((c.events for c in _coords(hass).values()
                    if getattr(c, "events", None) and c.events.token and secrets.compare_digest(c.events.token, token)), None)
        if hub is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        if not hub.allowed(request.remote):
            import logging  # noqa: PLC0415
            logging.getLogger(__name__).warning("Btechnics VIGI: melding van onbekend adres %s geweigerd", request.remote)
            return web.Response(status=HTTPStatus.FORBIDDEN)
        body = await request.content.read(2_000_000)
        data = parse_payload(body, request.headers.get("Content-Type", ""))
        if data is None:
            hub.debug = (hub.debug + [{"t": time.time(), "from": request.remote, "raw": body[:600].decode("utf-8", "replace")}])[-5:]
            return web.Response(status=HTTPStatus.BAD_REQUEST)
        hub.handle(data, request.remote)
        return web.json_response({"error_code": 0})

    async def get(self, request, token: str):
        return web.Response(status=HTTPStatus.METHOD_NOT_ALLOWED)


def _shares(hass: HomeAssistant):
    return [c.shares for c in _coords(hass).values() if getattr(c, "shares", None)]


class ShareAdminPhotoView(HomeAssistantView):
    """Foto uit een dossier voor de beheerder (bij een aangeduid moment)."""
    url = "/api/btechnics_vigi/dossier/{share_id}/{channel}/{ts}"
    name = "api:btechnics_vigi:dossier"
    requires_auth = True

    async def get(self, request, share_id: str, channel: str, ts: str):
        if not _admin(request):
            return web.Response(status=HTTPStatus.FORBIDDEN)
        for m in _shares(request.app["hass"]):
            s = m.shares.get(share_id)
            if s and channel.isdigit() and ts.isdigit():
                img = await m.photo(s, int(channel), int(ts), None)
                if img:
                    user = request["hass_user"]
                    m.viewed(user.id, user.name or user.id, s)
                    return web.Response(body=img, content_type="image/jpeg", headers={"Cache-Control": "no-store"})
        return web.Response(status=HTTPStatus.NOT_FOUND)


# ---------- pagina voor de kijker van een dossier (geen HA-login) ----------
# Het geheim staat na de # in de link en gaat enkel mee in de header X-Kijk: zo komt het in geen enkel logboek.
# Weigeren gebeurt met 403 en niet met 401: 401 telt mee voor de ip_ban van HA en zou het adres van het cafe blokkeren.
_KIJK_HTML = Path(__file__).parent / "kijk" / "kijk.html"
_NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow",
             "X-Content-Type-Options": "nosniff"}


_WEG = "Deze link werkt niet meer. Vraag een nieuwe aan je verantwoordelijke."


def _deny(msg: str, **extra) -> web.Response:
    return web.json_response({"error": msg, **extra}, status=HTTPStatus.FORBIDDEN, headers=_NO_STORE)


class KijkPageView(HomeAssistantView):
    url = "/api/btechnics_vigi/kijk"
    name = "api:btechnics_vigi:kijk"
    requires_auth = False

    async def get(self, request):
        html = await request.app["hass"].async_add_executor_job(_KIJK_HTML.read_text, "utf-8")
        nonce = secrets.token_urlsafe(16)
        csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; img-src blob: data:; media-src blob:; font-src 'self'; "
               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        return web.Response(text=html.replace("__NONCE__", nonce), content_type="text/html",
                            headers={**_NO_STORE, "Content-Security-Policy": csp})


class KijkApiView(HomeAssistantView):
    """Alles wat de kijker mag: aanmelden, bevestigen, gegevens, foto, moment aanduiden."""
    url = "/api/btechnics_vigi/kijk/{action}"
    name = "api:btechnics_vigi:kijk:api"
    requires_auth = False

    async def post(self, request, action: str):
        hass = request.app["hass"]
        managers = _shares(hass)
        token = request.headers.get("X-Kijk", "")
        wacht = web.json_response({"error": "Even geduld."}, status=HTTPStatus.SERVICE_UNAVAILABLE, headers=_NO_STORE)
        if not managers:
            return wacht
        m, hit = next(((m, h) for m in managers if (h := m.find(token))), (managers[0], None))
        if not hit and not all(x._loaded for x in managers):  # noqa: SLF001
            # Home Assistant start nog: de link is niet fout, de pagina probeert het zelf opnieuw
            return wacht
        if not hit:
            # enkel onbekende links afremmen: iedereen in het cafe zit achter hetzelfde adres
            if any(x.throttled(request.remote) for x in managers):
                return _deny("Even geduld en probeer straks opnieuw.")
            m.bad_token(request.remote)
            return _deny(_WEG, gone=True)
        s, v = hit
        if (request.content_length or 0) > 4000:
            return _deny("Te veel gegevens.")
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return _deny("Ongeldige aanvraag.")
        cookie = f"kijk_{v['id']}"
        try:
            secret = await m.enter_preview(v) if action == "info" else None
            if action == "open" or secret:
                secret = secret or await m.unlock(s, v, str(data.get("code", "")))
                r = web.json_response(m.viewer_view(s, v), headers=_NO_STORE)
                https = request.secure or request.headers.get("X-Forwarded-Proto") == "https"
                r.set_cookie(cookie, secret, max_age=max(60, int(s["expires"] - time.time())), httponly=True, secure=https,
                             samesite="Strict", path="/api/btechnics_vigi/kijk")
                return r
            if action == "code":
                await m.send_code(s, v)
                return web.json_response({"ok": True}, headers=_NO_STORE)
            if not m.session_ok(v, request.cookies.get(cookie)):
                # wa: de kijker kan zijn code zelf opvragen, hij gaat naar het nummer uit de lijst
                return _deny("Geef je code in.", code=True, wa=bool(v.get("phone") and v.get("sent") and m.messenger.ready),
                             gevraagd=(v.get("code_until") or 0) > time.time())
            if action == "accept":
                m.accept(v)
            elif not v.get("accepted") and action != "info":
                return _deny("Bevestig eerst de afspraken.")
            elif action == "foto":
                img = await m.photo(s, int(data["channel"]), int(data["ts"]), v)
                if not m.find(token):
                    return _deny(_WEG, gone=True)
                if img is None:
                    return web.Response(status=HTTPStatus.NOT_FOUND, headers=_NO_STORE)
                return web.Response(body=img, content_type="image/jpeg", headers=_NO_STORE)
            elif action == "beeld":
                r = await m.beeld(s, v, int(data["channel"]), int(data["ms"]), int(data.get("n", 1)))
                if not m.find(token):            # gestopt terwijl deze vraag op beeld wachtte
                    return _deny(_WEG, gone=True)
                if "data" not in r:
                    return web.json_response(r, headers=_NO_STORE)
                kop = ",".join(f"{a}:{d}:{n}" for (a, d), n in zip(r["stukken"], r["lengtes"], strict=True))
                return web.Response(body=r["data"], content_type="application/octet-stream", headers={**_NO_STORE, "X-Stukken": kop})
            elif action == "strookfoto":
                img = await m.strook(s, v, int(data["channel"]), [int(x) for x in list(data["ts"])[:60]])
                if not m.find(token):
                    return _deny(_WEG, gone=True)
                if img is None:
                    return web.Response(status=HTTPStatus.NOT_FOUND, headers=_NO_STORE)
                return web.Response(body=img, content_type="image/jpeg", headers=_NO_STORE)
            elif action == "hint":
                m.set_hint(s, v, int(data["ts"]))
            elif action == "moment":
                m.add_moment(s, v, int(data["channel"]), int(data["ts"]), data.get("x"), data.get("y"), data.get("note", ""))
            elif action == "wis":
                m.del_moment(s, v, str(data.get("id")))
            elif action != "info":
                return web.Response(status=HTTPStatus.NOT_FOUND, headers=_NO_STORE)
            view = m.viewer_view(s, v)
            # de pagina vraagt om de 15 s of er iets veranderde: de lijst met foto's niet telkens opnieuw sturen
            view["stand"] = hashlib.sha256(json.dumps(view, sort_keys=True).encode()).hexdigest()[:16]
            if action == "info" and data.get("stand") == view["stand"]:
                return web.json_response({"zelfde": True}, headers=_NO_STORE)
            return web.json_response(view, headers=_NO_STORE)
        except ShareError as e:
            return _deny(str(e))
        except (KeyError, TypeError, ValueError, OverflowError):
            return _deny("Ongeldige aanvraag.")


def _log_download(hass: HomeAssistant, user, clip, what: str = "gedownload") -> None:
    """Spoor van elke kopie van beelden (camerawet)."""
    tz = dt_util.get_default_time_zone()
    van = dt_util.as_local(dt_util.utc_from_timestamp(clip.start)).astimezone(tz)
    tot = dt_util.as_local(dt_util.utc_from_timestamp(clip.end)).astimezone(tz)
    msg = (f"opname {what} door {user.name}: {clip.channel_name} {van:%d/%m/%Y %H:%M:%S} tot {tot:%H:%M:%S}")
    try:
        from homeassistant.components.logbook import async_log_entry  # noqa: PLC0415
        async_log_entry(hass, "Btechnics VIGI", msg, DOMAIN)
    except Exception:  # noqa: BLE001  logboek niet geladen: dan enkel in het HA-log
        pass
    for m in _shares(hass):
        if getattr(m.coord, "clips", None) and m.coord.clips.clips.get(clip.id) is clip:
            m.note(user.name or user.id, f"opname {what}: {clip.channel_name} {van:%d/%m/%Y %H:%M:%S} tot {tot:%H:%M:%S}")
    import logging  # noqa: PLC0415
    log = logging.getLogger(__name__)
    (log.warning if what == "gedownload" else log.info)("Btechnics VIGI: %s", msg)


@callback
def async_register_views(hass: HomeAssistant) -> None:
    if hass.data.get(_KEY) or getattr(hass, "http", None) is None:
        return
    hass.data[_KEY] = True
    hass.http.register_view(SnapshotView())
    hass.http.register_view(ClipView())
    hass.http.register_view(StreamView())
    hass.http.register_view(EventPushView())
    hass.http.register_view(ShareAdminPhotoView())
    hass.http.register_view(KijkPageView())
    hass.http.register_view(KijkApiView())
