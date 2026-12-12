import csv
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from incidents.access import incidents_for, operator_organization, require_organization
from incidents.filters import filter_incidents
from incidents.forms import IncidentForm, MergeForm, StatusForm
from incidents.models import Incident, IncidentPhoto
from incidents.parsing import parse_message

DUPLICATE_RADIUS_M = 50
DUPLICATE_WINDOW = timedelta(hours=72)
DEFAULT_CENTER = (-25.292, -57.551)  # Asunción, as in LEAFLET_CONFIG


def _map_settings(user):
    organization = operator_organization(user)
    municipality = getattr(organization, "municipality", None) if organization else None
    if municipality:
        return {"center": [municipality.map_center.y, municipality.map_center.x], "zoom": municipality.map_zoom}
    return {"center": list(DEFAULT_CENTER), "zoom": 12}


def _add_photos(incident, files, kind="report"):
    for file in files:
        IncidentPhoto.objects.create(incident=incident, image=file, kind=kind)


@permission_required("incidents.add_incident")
def incident_create(request):
    organization = require_organization(request.user)
    if request.method == "POST":
        form = IncidentForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                incident = form.save(commit=False)
                incident.organization = organization
                incident.created_by = request.user
                incident.save()
                _add_photos(incident, form.cleaned_data["photos"])
            messages.success(request, f"Denuncia #{incident.pk} guardada.")
            if "another" in request.POST:
                return redirect("incident-create")
            return redirect(reverse("incident-map") + f"#denuncia-{incident.pk}")
    else:
        form = IncidentForm()
    return render(request, "incidents/create.html", {
        "form": form,
        "map_settings": _map_settings(request.user),
    })


@require_POST
@permission_required("incidents.add_incident", raise_exception=True)
def incident_parse(request):
    """What the form can pre-fill from a pasted WhatsApp message."""
    require_organization(request.user)
    result = parse_message(request.POST.get("text", ""))
    if result["reported_at"]:
        result["reported_at"] = timezone.localtime(result["reported_at"]).strftime("%Y-%m-%dT%H:%M")
    return JsonResponse(result)


def _thumb(incident):
    photo = next(iter(incident.photos.all()), None)
    return photo.thumb_url if photo else None


@require_GET
@permission_required("incidents.add_incident", raise_exception=True)
def incident_duplicates(request):
    """Open reports of the same organization close to a point, from the last days."""
    organization = require_organization(request.user)
    try:
        point = Point(float(request.GET["lng"]), float(request.GET["lat"]), srid=4326)
    except (KeyError, ValueError):
        return HttpResponseBadRequest("Faltan lat y lng.")
    nearby = (
        Incident.objects.filter(
            organization=organization,
            active=True,
            status__in=Incident.OPEN_STATUSES,
            reported_at__gte=timezone.now() - DUPLICATE_WINDOW,
            # A cheap, indexed box first (0.001 degrees is about 110 m), then metres.
            location__dwithin=(point, 0.001),
        )
        .annotate(distance=Distance("location", point))
        .filter(distance__lte=D(m=DUPLICATE_RADIUS_M))
        .order_by("distance")
        .prefetch_related("photos")[:5]
    )
    return JsonResponse({"duplicates": [
        {
            "id": incident.pk,
            "kinds": incident.kinds_display,
            "priority": incident.get_priority_display(),
            "status": incident.get_status_display(),
            "address": incident.address,
            "description": incident.description[:200],
            "distance_m": round(incident.distance.m),
            "reported_at": timezone.localtime(incident.reported_at).strftime("%d/%m %H:%M"),
            "thumb": _thumb(incident),
            "merge_url": reverse("incident-merge", args=[incident.pk]),
        }
        for incident in nearby
    ]})


@require_POST
@permission_required("incidents.change_incident")
def incident_merge(request, pk):
    """Add a second report of the same fallen tree to the first one."""
    incident = get_object_or_404(incidents_for(request.user), pk=pk)
    form = MergeForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, " ".join(e for errors in form.errors.values() for e in errors))
        return redirect("incident-create")
    data = form.cleaned_data
    with transaction.atomic():
        if data["raw_text"]:
            incident.raw_text = "\n\n".join(filter(None, [incident.raw_text, data["raw_text"]]))[:5000]
        incident.kinds = sorted(set(incident.kinds) | set(data["kinds"]), key=[k for k, _ in Incident.KIND_CHOICES].index)
        raised = incident.raise_priority(data["priority"]) if data["priority"] else False
        incident._change_reason = "Se sumó otra denuncia del mismo lugar"
        incident.save()
        _add_photos(incident, data["photos"])
    text = f"Se sumó a la denuncia #{incident.pk}."
    if raised:
        text += f" La prioridad subió a «{incident.get_priority_display()}»."
    messages.success(request, text)
    return redirect("incident-create")


@require_POST
@permission_required("incidents.change_incident", raise_exception=True)
def incident_status(request, pk):
    incident = get_object_or_404(incidents_for(request.user), pk=pk)
    form = StatusForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)
    incident.status = form.cleaned_data["status"]
    incident.save()
    return JsonResponse({"id": incident.pk, "status": incident.status, "status_display": incident.get_status_display()})


@permission_required("incidents.view_incident")
def incident_map(request):
    organization = operator_organization(request.user)
    if organization is None and not request.user.is_superuser:
        require_organization(request.user)
    return render(request, "incidents/map.html", {
        "map_settings": _map_settings(request.user),
        "page_settings": {
            "geoUrl": reverse("incident-geo"),
            "detailUrl": reverse("incident-detail", args=[0]),
            "statusUrl": reverse("incident-status", args=[0]),
            "exportUrl": reverse("incident-export"),
            "canChange": request.user.has_perm("incidents.change_incident"),
            "statuses": Incident.STATUS_CHOICES,
            "openStatuses": Incident.OPEN_STATUSES,
            "kinds": Incident.KIND_CHOICES,
            "priorities": Incident.PRIORITY_CHOICES,
        },
    })


EXPORT_COLUMNS = ["Número", "Hora del mensaje", "Dirección", "Ciudad", "Qué cayó", "Prioridad", "Estado",
                  "Horas hasta resolver", "Latitud", "Longitud"]


def write_csv(incidents, response):
    """The reports as CSV, without the reporters' details: it goes to press and authorities."""
    writer = csv.writer(response)
    writer.writerow(EXPORT_COLUMNS)
    for incident in incidents:
        hours = ""
        if incident.resolved_at:
            hours = round((incident.resolved_at - incident.reported_at).total_seconds() / 3600, 1)
        writer.writerow([
            incident.pk,
            timezone.localtime(incident.reported_at).strftime("%Y-%m-%d %H:%M"),
            incident.address,
            incident.city,
            incident.kinds_display,
            incident.get_priority_display(),
            incident.get_status_display(),
            hours,
            round(incident.location.y, 6),
            round(incident.location.x, 6),
        ])
    return response


def csv_response(incidents):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    response["Content-Disposition"] = f'attachment; filename="denuncias-{stamp}.csv"'
    response.write("﻿")  # So Excel reads the accents right
    return write_csv(incidents, response)


@require_GET
@permission_required("incidents.view_incident")
def incident_export(request):
    incidents = filter_incidents(incidents_for(request.user), request.GET).order_by("reported_at")
    return csv_response(incidents)
