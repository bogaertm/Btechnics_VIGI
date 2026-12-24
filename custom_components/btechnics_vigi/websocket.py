"""WebSocket-commando's. Opnames enkel voor beheerders (keuze Matthias 30/10/2026, camerawet)."""
from __future__ import annotations

import time
from urllib.parse import quote

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .api import VigiError
from . import roles
from .messages import MessageError
from .shares import INTRO, ShareError
from .const import DOMAIN

_REG = f"{DOMAIN}_ws_registered"


def _coords(hass: HomeAssistant) -> list:
    return list(hass.data.get(DOMAIN, {}).values())


def _coord(hass: HomeAssistant, entry_id: str | None):
    cs = _coords(hass)
    if entry_id:
        return next((c for c in cs if c.entry.entry_id == entry_id), None)
    return cs[0] if cs else None


@callback
def async_register_ws(hass: HomeAssistant) -> None:
    if hass.data.get(_REG):
        return
    hass.data[_REG] = True
    for f in (ws_clock, ws_channels, ws_days, ws_search, ws_replay, ws_replay_stop, ws_live, ws_webrtc, ws_ice, ws_clip_start, ws_clip_status,
              ws_clip_cancel, ws_events, ws_events_status,
              ws_names_set, ws_contacts, ws_share_list, ws_share_register, ws_share_create, ws_share_action, ws_koppel, ws_probe, ws_replay_probe):
        websocket_api.async_register_command(hass, f)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/channels", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_channels(hass, connection, msg):
    c = _coord(hass, msg.get("entry_id"))
    if not c:
        connection.send_error(msg["id"], "not_found", "geen recorder")
        return
    admin = roles.is_admin(hass, connection.user)
    # Audit 30/10/2026: gewone gebruikers kregen IP en MAC van recorder en camera's
    chans = [d if admin else {"channel": d["channel"], "name": d["name"], "online": d["online"]}
             for d in (c.data or [])]
    connection.send_result(msg["id"], {"entry_id": c.entry.entry_id, "host": c.client.host if admin else None,
                                       "channels": chans, "admin": admin})


def _hide_pw(txt: str, pw: str) -> str:
    """Wachtwoord ook in URL-gecodeerde vorm afschermen (review 30/10/2026)."""
    for v in {pw, quote(pw, safe=""), quote(pw)}:
        if v:
            txt = txt.replace(v, "***")
    return txt


def _admin_coord(hass, connection, msg):
    if not roles.is_admin(hass, connection.user):
        connection.send_error(msg["id"], "unauthorized", "enkel beheerders")
        return None
    c = _coord(hass, msg.get("entry_id"))
    if not c:
        connection.send_error(msg["id"], "not_found", "geen recorder")
    return c


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/record/days", vol.Optional("entry_id"): str,
                                  vol.Required("channel"): int, vol.Optional("start"): vol.Match(r"^\d{6}$"),
                                  vol.Optional("end"): vol.Match(r"^\d{6}$")})
@websocket_api.async_response
async def ws_days(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    now = dt_util.now()   # tijdzone van HA (audit 30/10/2026: was systeemtijd)
    end = msg.get("end") or now.strftime("%Y%m")
    y, m = now.year, now.month - 2  # standaard: deze maand en de 2 vorige
    if m <= 0:
        y, m = y - 1, m + 12
    start = msg.get("start") or f"{y}{m:02d}"
    try:
        days = await c.client.record_days(msg["channel"], start, end)
    except VigiError as e:
        connection.send_error(msg["id"], "vigi_error", str(e))
        return
    connection.send_result(msg["id"], {"channel": msg["channel"], "days": days, "start": start, "end": end})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/record/search", vol.Optional("entry_id"): str,
                                  vol.Required("channel"): int, vol.Required("day"): vol.Match(r"^\d{8}$")})
@websocket_api.async_response
async def ws_search(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    try:
        segs = await c.client.record_search(msg["channel"], msg["day"])
    except VigiError as e:
        connection.send_error(msg["id"], "vigi_error", str(e))
        return
    connection.send_result(msg["id"], {"channel": msg["channel"], "day": msg["day"], "segments": segs})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/replay", vol.Optional("entry_id"): str,
                                  vol.Required("channel"): int, vol.Required("start"): int, vol.Optional("end"): int})
@websocket_api.async_response
async def ws_replay(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    try:
        url = await c.replay.start(msg["channel"], msg["start"], msg.get("end"), connection.user.id)
    except Exception as e:  # noqa: BLE001  fout naar de kaart
        connection.send_error(msg["id"], "replay_error", str(e)[:200])
        return
    connection.send_result(msg["id"], {"url": url})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/replay/stop", vol.Optional("entry_id"): str,
                                  vol.Optional("url"): str})
@websocket_api.async_response
async def ws_replay_stop(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    connection.send_result(msg["id"], {"stopped": await c.replay.stop(connection.user.id, msg.get("url"))})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/live", vol.Optional("entry_id"): str,
                                  vol.Required("channel"): int})
@websocket_api.async_response
async def ws_live(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    if not c.channel(msg["channel"]):
        connection.send_error(msg["id"], "not_found", "onbekend kanaal")
        return
    try:
        url = await c.live.url(msg["channel"])
    except Exception as e:  # noqa: BLE001
        connection.send_error(msg["id"], "live_error", str(e)[:200])
        return
    connection.send_result(msg["id"], {"url": url})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/webrtc", vol.Optional("entry_id"): str,
                                  vol.Required("channel"): int, vol.Required("offer"): str})
@websocket_api.async_response
async def ws_webrtc(hass, connection, msg):
    """Live via WebRTC: SDP-aanbod van de browser naar go2rtc, antwoord terug (zonder trickle)."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    if not c.channel(msg["channel"]):
        connection.send_error(msg["id"], "not_found", "onbekend kanaal")
        return
    try:
        answer = await c.live.webrtc_answer(msg["channel"], msg["offer"])
    except Exception as e:  # noqa: BLE001
        connection.send_error(msg["id"], "webrtc_error", _hide_pw(str(e), c.client.password_for_diagnose())[:200])
        return
    ice = []
    try:
        from homeassistant.components.web_rtc import async_get_ice_servers  # noqa: PLC0415
        for s in async_get_ice_servers(hass):
            d = {"urls": s.urls}
            if getattr(s, "username", None):
                d.update(username=s.username, credential=s.credential)
            ice.append(d)
    except Exception:  # noqa: BLE001
        pass
    connection.send_result(msg["id"], {"answer": answer, "ice_servers": ice})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/ice", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_ice(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    ice = []
    try:
        from homeassistant.components.web_rtc import async_get_ice_servers  # noqa: PLC0415
        for s in async_get_ice_servers(hass):
            d = {"urls": s.urls}
            if getattr(s, "username", None):
                d.update(username=s.username, credential=s.credential)
            ice.append(d)
    except Exception:  # noqa: BLE001
        ice = [{"urls": ["stun:stun.home-assistant.io:3478"]}]
    connection.send_result(msg["id"], {"ice_servers": ice})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/clip/start", vol.Optional("entry_id"): str,
                                  vol.Required("channel"): int, vol.Required("start"): int, vol.Required("end"): int,
                                  vol.Optional("parts"): [[int]], vol.Optional("prefetch", default=False): bool})
@websocket_api.async_response
async def ws_clip_start(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    ch = c.channel(msg["channel"])
    parts = [p for p in (msg.get("parts") or []) if len(p) == 2 and p[1] > p[0]]
    try:
        clip = await c.clips.start(msg["channel"], ch["name"] if ch else f"Kanaal {msg['channel']}",
                                   msg["start"], msg["end"], parts, connection.user.name or connection.user.id,
                                   prefetch=msg["prefetch"])
    except Exception as e:  # noqa: BLE001
        connection.send_error(msg["id"], "clip_error", str(e)[:200])
        return
    connection.send_result(msg["id"], clip.status())


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/clip/status", vol.Optional("entry_id"): str,
                                  vol.Required("clip_id"): str})
@websocket_api.async_response
async def ws_clip_status(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    clip = c.clips.clips.get(msg["clip_id"])
    if not clip:
        connection.send_error(msg["id"], "not_found", "opname niet (meer) beschikbaar")
        return
    clip.used = time.time()
    connection.send_result(msg["id"], clip.status())


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/clip/cancel", vol.Optional("entry_id"): str,
                                  vol.Optional("keep", default=[]): [str]})
@websocket_api.async_response
async def ws_clip_cancel(hass, connection, msg):
    """Speler gesloten of ander venster: binnenhalen van deze gebruiker stoppen (recorderplaatsen vrijgeven)."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    n = await c.clips.cancel_user(connection.user.name or connection.user.id, set(msg["keep"]))
    connection.send_result(msg["id"], {"cancelled": n})


READ_ONLY = ("/openapi/module_list", "/openapi/added_devices", "/openapi/disks", "/openapi/event_server",
             "/openapi/record/days", "/openapi/resolution", "/openapi/bitrate", "/openapi/timing_mode",
             "/openapi/ntp", "/openapi/audio/capability")


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/probe", vol.Optional("entry_id"): str,
                                  vol.Required("path"): vol.In(READ_ONLY), vol.Optional("params"): dict})
@websocket_api.async_response
async def ws_probe(hass, connection, msg):
    """Diagnose: enkel GET op een vaste lijst leesadressen."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    try:
        res = await c.client.request("GET", msg["path"], params=msg.get("params"))
    except VigiError as e:
        connection.send_error(msg["id"], "vigi_error", str(e))
        return
    connection.send_result(msg["id"], res)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/replay_probe", vol.Optional("entry_id"): str,
                                  vol.Required("channel"): int, vol.Required("start"): int, vol.Required("end"): int,
                                  vol.Optional("tests", default=["ffmpeg", "rtsp", "scale2", "scale4", "scale8", "speed4"]): [str],
                                  vol.Optional("seconds", default=8): vol.All(int, vol.Range(min=3, max=30)),
                                  vol.Optional("stream", default=1): vol.In([1, 2])})
@websocket_api.async_response
async def ws_replay_probe(hass, connection, msg):
    """Diagnose: meet hoe snel de recorder een opname levert (enkel lezen)."""
    from .probe import decode_cost, ffmpeg_speed, rtsp_rate  # noqa: PLC0415

    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    try:
        await c.client.ensure_clock()
        url = c.client.replay_url(msg["channel"], msg["start"], msg["end"], msg["stream"])
    except VigiError as e:
        connection.send_error(msg["id"], "vigi_error", str(e))
        return
    sec = msg["seconds"]
    heads = {"rtsp": None, "scale2": {"Scale": "2.0"}, "scale4": {"Scale": "4.0"}, "scale8": {"Scale": "8.0"},
             "speed4": {"Speed": "4.0"}, "speed8": {"Speed": "8.0"}, "ratecontrol": {"Rate-Control": "no"}}
    out = {}
    for t in msg["tests"]:
        if t == "ffmpeg":
            try:
                from homeassistant.components.ffmpeg import get_ffmpeg_manager  # noqa: PLC0415
                binary = get_ffmpeg_manager(hass).binary
            except Exception:  # noqa: BLE001
                binary = "ffmpeg"
            out[t] = await ffmpeg_speed(binary, url, sec + 4)
        elif t in ("foto1", "foto5"):
            out[t] = await decode_cost(c.clips._binary(), url, int(t[4:]), sec)  # noqa: SLF001
        elif t in heads:
            out[t] = await rtsp_rate(url, c.client.username, c.client.password_for_diagnose(), heads[t], sec)
    connection.send_result(msg["id"], out)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/events", vol.Optional("entry_id"): str,
                                  vol.Required("channel"): int, vol.Required("day"): vol.Match(r"^\d{8}$")})
@websocket_api.async_response
async def ws_events(hass, connection, msg):
    """Meldingen van een dag voor de markeringen op de tijdlijn: [[tijd, soort, tekst], ...]."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    from datetime import datetime, timedelta  # noqa: PLC0415
    d = msg["day"]
    tz = dt_util.get_default_time_zone()
    a = datetime(int(d[:4]), int(d[4:6]), int(d[6:8]), tzinfo=tz)
    b = datetime.combine(a.date() + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    connection.send_result(msg["id"], {"enabled": c.events_enabled, "events": c.events.day(msg["channel"], a.timestamp(), b.timestamp())})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/events/status", vol.Optional("entry_id"): str,
                                  vol.Optional("sync", default=False): bool})
@websocket_api.async_response
async def ws_events_status(hass, connection, msg):
    """Diagnose: staat de event server op de recorder en wat kwam er binnen."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    if msg["sync"]:
        await c.events.async_sync(c.events_enabled)
    connection.send_result(msg["id"], {"enabled": c.events_enabled, "status": c.events.status,
                                       "received": c.events.received, "stored": len(c.events.events),
                                       "debug": c.events.debug})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/names/set", vol.Optional("entry_id"): str,
                                  vol.Required("names"): {vol.Coerce(int): str}})
@websocket_api.async_response
async def ws_names_set(hass, connection, msg):
    """Eigen namen voor de camera's, per kanaal."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    try:
        await c.async_set_names(msg["names"])
    except ValueError as e:
        connection.send_error(msg["id"], "invalid_name", str(e))
        return
    connection.send_result(msg["id"], {"channels": c.data or []})


def _kijk_base(hass) -> str | None:
    """Adres van buitenaf voor de links; zonder extern adres gebruikt de kaart het adres van de pagina."""
    from homeassistant.helpers.network import NoURLAvailableError, get_url  # noqa: PLC0415
    try:
        return get_url(hass, allow_internal=False, prefer_external=True)
    except NoURLAvailableError:
        return None


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/contacts", vol.Optional("entry_id"): str,
                                  vol.Required("action"): vol.In(["set", "delete"]), vol.Optional("contact"): str,
                                  vol.Optional("name", default=""): str, vol.Optional("phone", default=""): str})
@websocket_api.async_response
async def ws_contacts(hass, connection, msg):
    """Vaste lijst van kijkers met hun gsm-nummer."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    m = c.shares.messenger
    try:
        if msg["action"] == "set":
            await m.async_set(msg["name"], msg["phone"], msg.get("contact"))
        else:
            await m.async_delete(msg.get("contact", ""))
    except MessageError as e:
        connection.send_error(msg["id"], "contact_error", str(e))
        return
    connection.send_result(msg["id"], {"contacts": m.contacts})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/share/list", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_share_list(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    items = sorted(c.shares.shares.values(), key=lambda s: -s["created"])
    connection.send_result(msg["id"], {"shares": [c.shares.admin_view(s) for s in items], "base": _kijk_base(hass),
                                       "disk": dict(zip(("free", "used"), await hass.async_add_executor_job(c.shares.usage))),
                                       "wa": c.shares.messenger.ready, "intro": INTRO, "contacts": c.shares.messenger.contacts})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/koppeling", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_koppel(hass, connection, msg):
    """Open aanvragen uit de planning. Apart van share/list: een trage planning mag de dossiers niet ophouden."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    k = c.koppeling
    items = await k.lijst()
    connection.send_result(msg["id"], {"aan": k.aan, "aanvragen": items, "fout": k.fout or (k.fout_stand if k.uit else None), "wacht": len(k.uit)})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/share/register", vol.Optional("entry_id"): str,
                                  vol.Optional("share_id"): str})
@websocket_api.async_response
async def ws_share_register(hass, connection, msg):
    """Wie maakte, opende, bekeek of verwijderde wat; nieuwste eerst."""
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    sid = msg.get("share_id")
    rows = [r for r in reversed(c.shares.register) if not sid or r["share"] == sid]
    connection.send_result(msg["id"], {"register": rows[:500], "total": len(rows)})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/share/create", vol.Optional("entry_id"): str,
                                  vol.Required("title"): str, vol.Required("reason"): str,
                                  vol.Required("channels"): [int], vol.Required("start"): int, vol.Required("end"): int,
                                  vol.Optional("hint"): vol.Any(int, None), vol.Optional("hours", default=72): int,
                                  vol.Required("viewers"): [str], vol.Optional("contacts", default=[]): [str],
                                  vol.Optional("koppel"): vol.Any(vol.Match(r"^[0-9a-f]{32}$"), None)})
@websocket_api.async_response
async def ws_share_create(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    try:
        share, keys = await c.shares.create(connection.user, title=msg["title"], reason=msg["reason"], channels=msg["channels"],
                                            start=msg["start"], end=msg["end"], hint=msg.get("hint"), hours=msg["hours"],
                                            viewers=msg["viewers"], contacts=msg["contacts"], koppel=msg.get("koppel"))
    except ShareError as e:
        connection.send_error(msg["id"], "share_error", str(e))
        return
    connection.send_result(msg["id"], {"share": c.shares.admin_view(share), "keys": keys, "base": _kijk_base(hass)})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/share/action", vol.Optional("entry_id"): str,
                                  vol.Required("share_id"): str,
                                  vol.Required("action"): vol.In(["add", "renew", "revoke", "close", "delete", "restart", "send", "preview"]),
                                  vol.Optional("viewer"): str, vol.Optional("name"): str,
                                  vol.Optional("contact"): str, vol.Optional("intro"): str})
@websocket_api.async_response
async def ws_share_action(hass, connection, msg):
    c = _admin_coord(hass, connection, msg)
    if not c:
        return
    m, sid, act, key = c.shares, msg["share_id"], msg["action"], None
    who = connection.user.name or connection.user.id
    try:
        if act == "add":
            key = await m.add_viewer(sid, msg.get("name", ""), msg.get("contact"))
            m.note(who, f"kijker {key['name']} toegevoegd", m.get(sid))
        elif act == "renew":
            key = await m.renew(sid, msg.get("viewer", ""))
            m.note(who, f"nieuwe link voor {key['name']}", m.get(sid))
        elif act == "send":
            await m.send_link(sid, msg.get("viewer", ""), msg.get("intro", ""), _kijk_base(hass))
            m.note(who, f"link via WhatsApp verstuurd naar {m._viewer(m.get(sid), msg['viewer'])['name']}", m.get(sid))  # noqa: SLF001
        elif act == "preview":
            key = await m.preview(sid, connection.user)
        elif act == "revoke":
            await m.revoke(sid, msg.get("viewer", ""))
            m.note(who, f"toegang gestopt voor {m._viewer(m.get(sid), msg['viewer'])['name']}", m.get(sid))  # noqa: SLF001
        elif act == "close":
            await m.close(sid, who=who)
        elif act == "restart":
            await m.restart_prep(sid)
        else:
            await m.delete(sid, who)
    except ShareError as e:
        connection.send_error(msg["id"], "share_error", str(e))
        return
    s = m.shares.get(sid)
    connection.send_result(msg["id"], {"share": m.admin_view(s) if s else None, "keys": [key] if key else [], "base": _kijk_base(hass)})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/clock", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_clock(hass, connection, msg):
    """Diagnose: hoe leest de recorder het uur en wanneer is dat het laatst gemeten?"""
    c = _admin_coord(hass, connection, msg)
    if c:
        connection.send_result(msg["id"], c.clock.status())
