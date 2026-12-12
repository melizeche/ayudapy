"""Pull the useful parts out of a WhatsApp message pasted by an operator.

The parser is deliberately forgiving: whatever it does not recognise stays in
the pasted text, which is saved with the report, so the operator can fill the
rest by hand.
"""
import ipaddress
import re
import socket
from datetime import datetime
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from django.utils import timezone

# Paraguay, with a little margin: coordinates outside it are a typo or a joke.
PARAGUAY_BOUNDS = {"min_lat": -27.7, "max_lat": -19.2, "min_lng": -62.7, "max_lng": -54.2}

# "[18:42, 11/12/2026] Juan Pérez: ..." as WhatsApp Web copies a message.
# Some phones use "11/12/26" and some add seconds or a 12-hour clock.
HEADER_RE = re.compile(
    r"^\[(?P<time>\d{1,2}:\d{2}(?::\d{2})?(?:\s?[ap]\.?\s?m\.?)?),\s*"
    r"(?P<date>\d{1,2}/\d{1,2}/\d{2,4})\]\s*(?P<sender>[^:\n]{1,80}):",
    re.IGNORECASE | re.MULTILINE,
)
# Paraguayan mobile numbers, with or without +595 and with any spacing.
PHONE_RE = re.compile(r"(?:\+?595[\s-]?|0)9\d{2}(?:[\s-]?\d){6}")
COORD = r"-?\d{1,2}\.\d{3,}"
URL_RE = re.compile(r"https?://[^\s<>\"']+")
GOOGLE_PATTERNS = [
    re.compile(rf"!3d(?P<lat>{COORD})!4d(?P<lng>{COORD})"),
    re.compile(rf"[?&](?:q|query|ll|destination)=(?:loc:)?(?P<lat>{COORD})(?:,|%2C)\s*(?P<lng>{COORD})", re.I),
    re.compile(rf"/@(?P<lat>{COORD}),(?P<lng>{COORD})"),
    re.compile(rf"/(?:place|search|dir)/(?P<lat>{COORD})(?:,|%2C)\+?(?P<lng>{COORD})", re.I),
]
LOOSE_COORDS_RE = re.compile(rf"(?<![\d.])(?P<lat>{COORD})\s*[,;]\s*(?P<lng>{COORD})(?![\d.])")

SHORT_LINK_HOSTS = {"maps.app.goo.gl", "goo.gl"}
MAX_REDIRECTS = 3
TIMEOUT = 3

KIND_WORDS = {
    "tree": ("árbol", "arbol", "rama", "tronco", "yvyra"),
    "wires": ("cable",),
    "pole": ("columna", "poste"),
}
PRIORITY_WORDS = [
    ("on_property", ("casa", "auto", "vehículo", "vehiculo", "techo", "muralla", "coche")),
    ("blocks_street", ("calle", "avenida", "ruta", "paso", "tránsito", "transito", "cruza")),
    ("sidewalk", ("vereda",)),
]


def in_paraguay(lat, lng):
    b = PARAGUAY_BOUNDS
    return b["min_lat"] <= lat <= b["max_lat"] and b["min_lng"] <= lng <= b["max_lng"]


def coordinates_in(text):
    """``(lat, lng)`` from a Google Maps link or bare coordinates in ``text``."""
    for pattern in GOOGLE_PATTERNS + [LOOSE_COORDS_RE]:
        for match in pattern.finditer(text):
            lat, lng = float(match["lat"]), float(match["lng"])
            if in_paraguay(lat, lng):
                return lat, lng
    return None


def short_links_in(text):
    return [url for url in URL_RE.findall(text) if (urlsplit(url).hostname or "").lower() in SHORT_LINK_HOSTS]


def _is_public_host(host):
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except (socket.gaierror, UnicodeError):
        return False
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global:
            return False
    return bool(addresses)


class ShortLinkError(Exception):
    """A short link that did not lead to coordinates. ``message`` is what the operator sees."""

    message = "El link no trae coordenadas: marcá la ubicación en el mapa."


class NotGoogleError(ShortLinkError):
    message = "El link lleva a un sitio que no es de Google."


class ConsentPageError(ShortLinkError):
    message = "Google pidió aceptar cookies y no mostró la ubicación: marcala en el mapa."


class UnreachableError(ShortLinkError):
    message = "Google no respondió: marcá la ubicación en el mapa."


class TooManyRedirectsError(ShortLinkError):
    message = "El link redirige demasiadas veces: marcá la ubicación en el mapa."


# The only hosts a short link may lead through. Requests are rebuilt on these
# constants, never on the host as written in the pasted text.
ALLOWED_HOSTS = {host: host for host in (
    "maps.app.goo.gl", "goo.gl", "google.com", "www.google.com", "maps.google.com",
    "google.com.py", "www.google.com.py", "maps.google.com.py",
)}
CONSENT_HOSTS = {"consent.google.com", "consent.google.com.py"}


def resolve_short_link(url, session=None):
    """Follow a maps.app.goo.gl link, one hop at a time, to its coordinates.

    Every hop must stay on a known Google host that resolves to a public
    address, so a pasted link cannot make the server fetch anything else.
    """
    session = session or requests
    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if host in CONSENT_HOSTS:
            raise ConsentPageError()
        if parts.scheme != "https" or host not in ALLOWED_HOSTS or parts.port not in (None, 443):
            raise NotGoogleError()
        coordinates = coordinates_in(url)
        if coordinates:
            return coordinates
        safe_host = ALLOWED_HOSTS[host]
        if not _is_public_host(safe_host):
            raise UnreachableError()
        safe_url = urlunsplit(("https", safe_host, parts.path, parts.query, ""))
        try:
            response = session.get(
                safe_url, allow_redirects=False, timeout=TIMEOUT,
                headers={"User-Agent": "Mozilla/5.0 (compatible; ayudapy)"},
            )
        except requests.RequestException as e:
            raise UnreachableError() from e
        location = response.headers.get("Location")
        if response.status_code in (301, 302, 303, 307, 308) and location:
            url = urljoin(safe_url, location)
            continue
        coordinates = coordinates_in(response.text[:200_000]) if response.status_code == 200 else None
        if coordinates:
            return coordinates
        raise ShortLinkError()
    raise TooManyRedirectsError()


def _parse_header_datetime(time_text, date_text):
    time_text = re.sub(r"[\s.]", "", time_text.lower())
    day, month, year = (int(part) for part in date_text.split("/"))
    if year < 100:
        year += 2000
    meridiem = None
    if time_text.endswith(("am", "pm")):
        meridiem, time_text = time_text[-2:], time_text[:-2]
    pieces = [int(piece) for piece in time_text.split(":")]
    hour, minute = pieces[0], pieces[1]
    second = pieces[2] if len(pieces) > 2 else 0
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    try:
        moment = datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None
    return timezone.make_aware(moment)


def _normalise_phone(phone):
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("595"):
        digits = "0" + digits[3:]
    return digits


def _words_in(text, words):
    return any(re.search(rf"\b{re.escape(word)}", text) for word in words)


def parse_message(text, resolve_links=True):
    """Everything worth pre-filling from a pasted WhatsApp message.

    Returns a dict with ``lat``/``lng`` (or ``None``), ``reported_at``,
    ``reporter_name``, ``reporter_phone``, ``kinds``, ``priority``,
    ``description`` and ``warnings`` for the operator.
    """
    text = (text or "").strip()
    result = {
        "lat": None, "lng": None, "reported_at": None, "reporter_name": "", "reporter_phone": "",
        "kinds": [], "priority": None, "description": "", "warnings": [],
    }
    if not text:
        return result

    body = text
    header = HEADER_RE.search(text)
    if header:
        result["reported_at"] = _parse_header_datetime(header["time"], header["date"])
        sender = header["sender"].strip()
        if PHONE_RE.fullmatch(sender.replace("‪", "").replace("‬", "").strip()):
            result["reporter_phone"] = _normalise_phone(sender)
        else:
            result["reporter_name"] = sender
        body = HEADER_RE.sub("", text)

    if not result["reporter_phone"]:
        phone = PHONE_RE.search(body)
        if phone:
            result["reporter_phone"] = _normalise_phone(phone.group())

    coordinates = coordinates_in(text)
    if not coordinates and resolve_links:
        for link in short_links_in(text):
            try:
                coordinates = resolve_short_link(link)
                break
            except ShortLinkError as e:
                result["warnings"].append(type(e).message)
    if coordinates:
        result["lat"], result["lng"] = coordinates
    elif not result["warnings"]:
        result["warnings"].append("No encontré la ubicación: marcala en el mapa.")

    lowered = body.lower()
    result["kinds"] = [kind for kind, words in KIND_WORDS.items() if _words_in(lowered, words)]
    for priority, words in PRIORITY_WORDS:
        if _words_in(lowered, words):
            result["priority"] = priority
            break

    description = URL_RE.sub("", body)
    description = re.sub(r"[ \t]+", " ", description)
    description = re.sub(r"\n\s*\n+", "\n", description).strip()
    result["description"] = description[:2000]
    return result
