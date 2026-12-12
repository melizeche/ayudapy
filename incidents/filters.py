"""Filters shared by the coordination map's API and its CSV export."""
from datetime import timedelta

from django.contrib.gis.geos import Polygon
from django.utils import timezone

from incidents.models import Incident

SINCE = {"48h": timedelta(hours=48), "7d": timedelta(days=7)}


def _values(params, name):
    """Values given as ``a,b`` or as repeated ``name=a&name=b`` (a plain form submit)."""
    raw = params.getlist(name) if hasattr(params, "getlist") else [params.get(name, "")]
    return [value for item in raw for value in item.split(",") if value]


def filter_incidents(queryset, params):
    """Apply ``status``, ``kinds``, ``priority``, ``since`` and ``in_bbox`` from a query dict.

    ``status`` defaults to the open ones; ``status=all`` shows every report.
    ``kinds`` keeps reports with any of the given kinds.
    """
    statuses = _values(params, "status") or ["open"]
    if "all" not in statuses:
        if "open" in statuses:
            statuses = [s for s in statuses if s != "open"] + Incident.OPEN_STATUSES
        queryset = queryset.filter(status__in=statuses)

    kinds = [kind for kind in _values(params, "kinds") if kind in dict(Incident.KIND_CHOICES)]
    if kinds:
        queryset = queryset.filter(kinds__overlap=kinds)

    priorities = _values(params, "priority")
    if priorities:
        queryset = queryset.filter(priority__in=priorities)

    since = params.get("since")
    if since in SINCE:
        queryset = queryset.filter(reported_at__gte=timezone.now() - SINCE[since])

    bbox = _values(params, "in_bbox")
    if len(bbox) == 4:
        try:
            xmin, ymin, xmax, ymax = (float(value) for value in bbox)
        except ValueError:
            pass
        else:
            queryset = queryset.filter(location__within=Polygon.from_bbox((xmin, ymin, xmax, ymax)))
    return queryset.filter(active=True)
