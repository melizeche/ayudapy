"""Reverse geocoding with Nominatim, shared by every model that stores a city."""
import logging

from django.conf import settings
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
    geolocator = Nominatim(user_agent=settings.NOMINATIM_USER_AGENT, timeout=GEOCODER_TIMEOUT)
    lon, lat = point.coords
    try:
        location = geolocator.reverse(f"{lat}, {lon}", language="es")
        address = location.raw.get("address") if location else None
        if not address:
            return ""
        city = address.get("city") or address.get("town") or address.get("locality") or ""
        if not isinstance(city, str):
            raise TypeError(f"city is not a string: {city!r}")
        return city
    except Exception as e:
        logger.error(f"Geolocator unavailable: {repr(e)}")
        return None


def _stored_location(instance):
    """The location saved in the database for ``instance``, or ``None`` if it is new."""
    if instance._state.adding or instance.pk is None:
        return None
    return type(instance)._default_manager.filter(pk=instance.pk).values_list("location", flat=True).first()


def update_city(instance):
    """Set ``instance.city`` and ``instance.city_code`` from its location.

    Nominatim is only asked for new records, when the location changed, or when
    the city is still missing. If it fails, a record that was not moved keeps
    its city; a new or moved one is left without one.
    """
    stored = _stored_location(instance)
    unchanged = stored is not None and stored == instance.location
    if unchanged and instance.city:
        return

    city = get_city(instance.location)
    if city is None:
        if unchanged:
            return
        city = ""
    instance.city = city
    instance.city_code = city_to_code(city)
