"""Private API behind the coordination map. Not part of the public /api/v1 index."""
from datetime import timedelta

from django.db.models import F, FloatField, Func
from django.utils import timezone
from rest_framework import generics, permissions
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView

from incidents.access import incidents_for, operator_organization
from incidents.filters import filter_incidents
from incidents.models import Incident, IncidentPhoto
from incidents.serializers import IncidentDetailSerializer


class OperatorPermissions(permissions.DjangoModelPermissions):
    """Model permissions that also cover reads, for operators of an organization.

    DRF's ``DjangoModelPermissions`` asks for no permission on GET, so any
    logged-in user could read. Here GET needs ``view_incident`` too, and the
    user needs an operator profile (superusers excepted).
    """

    perms_map = {
        **permissions.DjangoModelPermissions.perms_map,
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "HEAD": ["%(app_label)s.view_%(model_name)s"],
    }

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return request.user.is_superuser or operator_organization(request.user) is not None


class OperatorAPIMixin:
    authentication_classes = [SessionAuthentication]
    permission_classes = [OperatorPermissions]

    def get_queryset(self):
        return incidents_for(self.request.user)


class IncidentGeoView(OperatorAPIMixin, APIView):
    """GeoJSON of the reports, for the heat and marker layers. No personal data."""

    # DjangoModelPermissions reads the model from here.
    queryset = Incident.objects.none()

    def get(self, request):
        rows = filter_incidents(self.get_queryset(), request.query_params).annotate(
            lon=Func(F("location"), function="ST_X", output_field=FloatField()),
            lat=Func(F("location"), function="ST_Y", output_field=FloatField()),
        ).values_list("pk", "kinds", "priority", "status", "address", "reported_at", "lon", "lat")
        rows = list(rows)
        thumbs = {}
        for incident_id, image in (
            IncidentPhoto.objects.filter(incident_id__in=[row[0] for row in rows], kind="report")
            .order_by("-added").values_list("incident_id", "image")
        ):
            thumbs[incident_id] = image
        storage = IncidentPhoto._meta.get_field("image").storage
        features = []
        for pk, kinds, priority, status, address, reported_at, lon, lat in rows:
            incident = Incident(kinds=kinds, priority=priority)
            thumb = None
            if pk in thumbs:
                url = storage.url(thumbs[pk])
                root, _, extension = url.rpartition(".")
                thumb = f"{root}_th.{extension}" if root else url
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "pk": pk,
                    "kinds": kinds,
                    "priority": priority,
                    "status": status,
                    "address": address,
                    "weight": incident.weight,
                    "reported_at": timezone.localtime(reported_at).isoformat(),
                    "thumb": thumb,
                },
            })
        return Response({"type": "FeatureCollection", "features": features, "summary": self.summary()})

    def summary(self):
        """Counters for the top of the map, whatever the filters."""
        incidents = self.get_queryset().filter(active=True)
        open_incidents = incidents.filter(status__in=Incident.OPEN_STATUSES)
        now = timezone.now()
        start_of_day = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        return {
            "open": open_incidents.count(),
            "open_by_kind": {kind: open_incidents.filter(kinds__contains=[kind]).count() for kind, _ in Incident.KIND_CHOICES},
            "new_last_hour": incidents.filter(reported_at__gte=now - timedelta(hours=1)).count(),
            "resolved_today": incidents.filter(resolved_at__gte=start_of_day).count(),
        }


class IncidentDetailView(OperatorAPIMixin, generics.RetrieveAPIView):
    """Everything about one report, for its popup, including the reporter's phone."""

    serializer_class = IncidentDetailSerializer

    def get_queryset(self):
        return super().get_queryset().prefetch_related("photos").select_related("created_by")
