from django.urls import path

from incidents import api, views

urlpatterns = [
    path("denuncias/", views.incident_map, name="incident-map"),
    path("denuncias/nueva", views.incident_create, name="incident-create"),
    path("denuncias/analizar", views.incident_parse, name="incident-parse"),
    path("denuncias/duplicados", views.incident_duplicates, name="incident-duplicates"),
    path("denuncias/exportar.csv", views.incident_export, name="incident-export"),
    path("denuncias/<int:pk>/estado", views.incident_status, name="incident-status"),
    path("denuncias/<int:pk>/sumar", views.incident_merge, name="incident-merge"),
    # Private API, kept out of the public router in conf/api_urls.py
    path("api/v1/incidents/geo", api.IncidentGeoView.as_view(), name="incident-geo"),
    path("api/v1/incidents/<int:pk>", api.IncidentDetailView.as_view(), name="incident-detail"),
]
