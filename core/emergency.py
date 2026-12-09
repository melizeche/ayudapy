"""Settings for the special page for the victims of the Asunción storm.

Everything about the emergency page that may need a quick change during the
emergency (when it starts, which area it covers, which phone numbers it shows)
lives here, so it can be edited without touching the view or the template.
"""
import datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.gis.geos import Polygon
from django.db.models import Q

ASUNCION_TZ = ZoneInfo("America/Asuncion")

# Requests posted from this moment on are shown on the page: the night of the
# storm. ``EMERGENCY_START`` in the environment (ISO 8601, e.g.
# "2026-12-08T18:00") overrides it without a code change.
DEFAULT_START = datetime.datetime(2026, 12, 8, 18, 0, tzinfo=ASUNCION_TZ)

# Requests whose geocoded city is Asunción are shown. So are those whose pin
# falls inside this box around the city, because the geocoder sometimes fails
# and leaves the city empty.
CITY_CODE = "Asuncion"
# (min longitude, min latitude, max longitude, max latitude)
ASUNCION_BBOX = (-57.68, -25.36, -57.52, -25.21)

# Where the map opens: downtown Asunción.
MAP_CENTER = (-25.2900, -57.5900)
MAP_ZOOM = 13

# Phone numbers shown on the page. ``tel`` is what the phone dials.
EMERGENCY_CONTACTS = [
    {"name": "Sistema de Emergencias 911 (Policía Nacional)", "number": "911", "tel": "911"},
    {"name": "Bomberos Voluntarios (CBVP)", "number": "132", "tel": "132"},
    {"name": "Bomberos Amarillos", "number": "131", "tel": "131"},
    {"name": "Emergencias médicas (SEME)", "number": "141", "tel": "141"},
    {"name": "ANDE: cortes de luz y cables caídos", "number": "160", "tel": "160"},
]

MUNICIPALITY_CONTACTS = [
    {
        "name": "Municipalidad de Asunción: emergencias y pedidos de asistencia",
        "number": "0992 495 633",
        "tel": "+595992495633",
    },
    {
        "name": "Municipalidad de Asunción: árboles caídos (Aseo Urbano)",
        "number": "0985 853 144",
        "tel": "+595985853144",
    },
]


def start():
    """The moment from which requests count as part of the emergency."""
    value = getattr(settings, "EMERGENCY_START", None)
    if not value:
        return DEFAULT_START
    parsed = datetime.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ASUNCION_TZ)
    return parsed


def area_filter():
    """A filter for the requests made in Asunción."""
    bbox = Polygon.from_bbox(ASUNCION_BBOX)
    bbox.srid = 4326
    return Q(city_code=CITY_CODE) | Q(location__within=bbox)
