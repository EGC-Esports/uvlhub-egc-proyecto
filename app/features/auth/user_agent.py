"""Lectura del User-Agent para describir el dispositivo de una sesión (WI-4.1, #21).

Werkzeug dejó de interpretar el User-Agent en la versión 2.1, y una librería
externa solo para enseñar "Chrome en Windows" no compensa: bastan unas reglas
para los navegadores y sistemas más comunes. Lo que no se reconoce queda como
"Unknown", y el User-Agent completo se guarda igualmente en la sesión.
"""

import re
from dataclasses import dataclass

UNKNOWN = "Unknown"

DEVICE_DESKTOP = "desktop"
DEVICE_MOBILE = "mobile"
DEVICE_TABLET = "tablet"
DEVICE_BOT = "bot"
DEVICE_UNKNOWN = "unknown"

# El orden importa: Edge y Opera llevan "Chrome/" en su User-Agent, y Chrome
# lleva "Safari/". Se comprueba primero el más específico.
_BROWSERS = (
    ("edg/", "Edge"),
    ("edga/", "Edge"),
    ("edgios/", "Edge"),
    ("opr/", "Opera"),
    ("opera", "Opera"),
    ("samsungbrowser/", "Samsung Internet"),
    ("firefox/", "Firefox"),
    ("fxios/", "Firefox"),
    ("crios/", "Chrome"),
    ("chromium/", "Chromium"),
    ("chrome/", "Chrome"),
    ("safari/", "Safari"),
    ("msie ", "Internet Explorer"),
    ("trident/", "Internet Explorer"),
)

# Android antes que Linux, e iOS antes que macOS (el iPad se anuncia como Mac).
_OPERATING_SYSTEMS = (
    ("windows", "Windows"),
    ("android", "Android"),
    ("iphone", "iOS"),
    ("ipad", "iOS"),
    ("ipod", "iOS"),
    ("cros", "ChromeOS"),
    ("mac os x", "macOS"),
    ("macintosh", "macOS"),
    ("linux", "Linux"),
)

_BOT_PATTERN = re.compile(r"(?:^|[^a-z])bot(?:$|[^a-z])|bot[;/]|crawler|spider|curl/|wget/|python-requests|httpx")


@dataclass(frozen=True)
class DeviceInfo:
    browser: str
    operating_system: str
    device_type: str

    @property
    def label(self) -> str:
        """Texto corto para mostrar al usuario, p. ej. "Chrome on Windows"."""
        if self.browser == UNKNOWN and self.operating_system == UNKNOWN:
            return "Unknown device"
        if self.operating_system == UNKNOWN:
            return self.browser
        if self.browser == UNKNOWN:
            return self.operating_system
        return f"{self.browser} on {self.operating_system}"


def _first_match(ua: str, rules) -> str:
    for marker, name in rules:
        if marker in ua:
            return name
    return UNKNOWN


def _device_type(ua: str, operating_system: str) -> str:
    if _BOT_PATTERN.search(ua):
        return DEVICE_BOT
    if "ipad" in ua or "tablet" in ua or (operating_system == "Android" and "mobile" not in ua):
        return DEVICE_TABLET
    if "mobi" in ua or "iphone" in ua or "ipod" in ua:
        return DEVICE_MOBILE
    if operating_system == UNKNOWN:
        return DEVICE_UNKNOWN
    return DEVICE_DESKTOP


def parse_user_agent(user_agent: str | None) -> DeviceInfo:
    """Navegador, sistema operativo y tipo de dispositivo a partir del User-Agent."""
    ua = (user_agent or "").strip().lower()
    if not ua:
        return DeviceInfo(UNKNOWN, UNKNOWN, DEVICE_UNKNOWN)
    operating_system = _first_match(ua, _OPERATING_SYSTEMS)
    return DeviceInfo(
        browser=_first_match(ua, _BROWSERS),
        operating_system=operating_system,
        device_type=_device_type(ua, operating_system),
    )
