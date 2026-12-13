"""Reverse geocoding with Nominatim, shared by every model that stores a city."""
import logging

from geopy.geocoders import Nominatim

from core.utils import city_to_code


logger = logging.getLogger(__name__)

# geopy's default is 1 second, which Nominatim often exceeds.
GEOCODER_TIMEOUT = 3


def get_city(point):
    """The name of the city at ``point``, in Spanish.

    Returns ``""`` when Nominatim answers but names no city there, and ``None``
    when Nominatim could not be asked (timeout, outage, unexpected answer).
    """
    geolocator = Nominatim(user_agent="ayudapy", timeout=GEOCODER_TIMEOUT)
    lon, lat = point.coords
    try:
        location = geolocator.reverse(f"{lat}, {lon}", language="es")
        address = location.raw.get("address") if location else None
    except Exception as e:
        logger.error(f"Geolocator unavailable: {repr(e)}")
        return None
    if not address:
        return ""
    return address.get("city") or address.get("town") or address.get("locality") or ""


def update_city(instance):
    """Set ``instance.city`` and ``instance.city_code`` from its location.

    If Nominatim fails they are left as they are: empty on a new record, the
    previous values on an existing one.
    """
    city = get_city(instance.location)
    if city is not None:
        instance.city = city
        instance.city_code = city_to_code(city)
