"""Reverse geocoding with Nominatim, shared by every model that stores a city."""
import logging

from django.conf import settings
from django.utils.text import slugify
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
    area = _get_area(point)
    return area[0] if area is not None else None


def _get_area(point):
    """Read the city and department together, without storing the rest of the address."""
    geolocator = Nominatim(user_agent=settings.NOMINATIM_USER_AGENT, timeout=GEOCODER_TIMEOUT)
    lon, lat = point.coords
    try:
        location = geolocator.reverse(f"{lat}, {lon}", language="es")
        address = location.raw.get("address") if location else None
        if not address:
            return "", ""
        city = address.get("city") or address.get("town") or address.get("locality") or ""
        if not isinstance(city, str):
            raise TypeError(f"city is not a string: {city!r}")
        department = address.get("state") or address.get("province") or ""
        if not isinstance(department, str) or len(department) > 128:
            department = ""
        return city, department.strip()
    except Exception as e:
        logger.error(f"Geolocator unavailable: {repr(e)}")
        return None


def _stored_location(instance):
    """The location saved in the database for ``instance``, or ``None`` if it is new."""
    if instance._state.adding or instance.pk is None:
        return None
    return type(instance)._default_manager.filter(pk=instance.pk).values_list("location", flat=True).first()


def update_city(instance, *, include_department=False):
    """Set the city and its code, and for help requests also the department and its code.

    Nominatim is only asked for new records, when the location changed, or when
    the city is still missing. If it fails, a record that was not moved keeps
    its city; a new or moved one is left without one.
    """
    stored = _stored_location(instance)
    unchanged = stored is not None and stored == instance.location
    if unchanged and instance.city:
        return

    area = _get_area(instance.location)
    if area is None:
        if unchanged:
            return
        area = "", ""
    city, department = area
    instance.city = city
    instance.city_code = city_to_code(city)
    if include_department:
        instance.department = department
        instance.department_code = slugify(department)
