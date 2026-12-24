"""Constanten voor Btechnics VIGI (TP-Link VIGI NVR via OpenAPI)."""
DOMAIN = "btechnics_vigi"
OPENAPI_PORT = 20443
RTSP_PORT = 554
SCAN_INTERVAL_S = 60
# Opnames: enkel hoofdstream (= storage stream op de recorder), zie VIGI NVR OpenAPI v1.4 hoofdstuk 5.3
REPLAY_STREAM = 1
LIVE_STREAM = 2  # substream, H.264 sinds 30/10/2026
MAX_REPLAY_S = 4 * 3600
# Niemand kan verder terug dan 30 dagen, ook een beheerder niet (Matthias 23/12/2026, camerawet art. 6)
MAX_AGE_S = 30 * 86400
TOO_OLD = "Beelden ouder dan 30 dagen zijn niet beschikbaar (camerawet art. 6)."
CONF_CAMERA_ENTITIES = "camera_entities"
CONF_EVENTS = "events"
# Koppeling met een planning die om een dossier kan vragen (koppeling.py)
CONF_KOPPEL_URL = "koppel_url"
CONF_KOPPEL_TOKEN = "koppel_token"
