"""Who sees which reports: each operator only sees their own organization's."""
from django.core.exceptions import PermissionDenied

from incidents.models import Incident


def operator_organization(user):
    """The organization ``user`` works for, or ``None``."""
    profile = getattr(user, "operator_profile", None) if user.is_authenticated else None
    return profile.organization if profile else None


def incidents_for(user):
    """The reports ``user`` may see. Superusers see every organization's."""
    if not user.is_authenticated:
        return Incident.objects.none()
    if user.is_superuser:
        return Incident.objects.all()
    organization = operator_organization(user)
    if organization is None:
        return Incident.objects.none()
    return Incident.objects.filter(organization=organization)


def require_organization(user):
    """The user's organization, or a 403 when they are not an operator."""
    organization = operator_organization(user)
    if organization is None:
        raise PermissionDenied("Tu usuario no está asociado a ninguna municipalidad.")
    return organization
