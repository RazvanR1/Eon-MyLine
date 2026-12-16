"""Constante pentru integrarea Myline."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "myline"

# Date de conectare la API-ul public folosit de portalul web E.ON Myline.
API_BASE: Final = "https://api2.eon.ro"
API_PUBLIC_KEY: Final = "674e9032df9d456fa371e17a4097a5b8"
CLIENT_SOURCE: Final = "mylineWeb"

# Chei folosite în config entry.
CONF_CONTRACTS: Final = "contracts"
CONF_TOKENS: Final = "tokens"
CONF_REFRESH_HOURS: Final = "refresh_hours"

DEFAULT_REFRESH_HOURS: Final = 6
MIN_REFRESH_HOURS: Final = 1
MAX_REFRESH_HOURS: Final = 48

# Cât de des se reîncarcă arhivele grele (facturi achitate, plăți, istoric).
HEAVY_DATA_EVERY: Final = timedelta(hours=24)

# Coduri de eroare întoarse de API.
ERR_SECOND_FACTOR: Final = "6054"
ERR_BAD_CAPTCHA: Final = "6051"
ERR_TOO_MANY_ATTEMPTS: Final = ("6050", "6058", "6068")
ERR_BAD_CREDENTIALS: Final = ("6001", "6002", "6003", "6102", "6103", "6104", "6105", "6106")

SUBMIT_CHANNEL: Final = "WEBSITE"

SERVICE_SEND_READING: Final = "trimite_index"
ATTR_READING: Final = "valoare"
