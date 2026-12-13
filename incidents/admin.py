from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from leaflet.admin import LeafletGeoAdmin

from incidents.access import operator_organization
from incidents.models import Incident, IncidentPhoto, MunicipalityConfig, OperatorProfile


class IncidentPhotoInline(admin.TabularInline):
    model = IncidentPhoto
    extra = 1
    fields = ("image", "kind", "added")
    readonly_fields = ("added",)


def _set_status(status, label):
    def action(modeladmin, request, queryset):
        # One by one, so each change lands in the history and sets resolved_at.
        for incident in queryset:
            incident.status = status
            incident.save()
    action.short_description = f"Marcar seleccionadas como {label}"
    action.__name__ = f"mark_{status}"
    return action


def export_csv(modeladmin, request, queryset):
    from incidents.views import csv_response

    return csv_response(queryset.order_by("reported_at"))


export_csv.short_description = "Exportar seleccionadas a CSV"


@admin.register(Incident)
class IncidentAdmin(LeafletGeoAdmin):
    list_display = ("id", "kinds_display", "status", "priority", "address", "city", "reported_at", "created_by")
    list_filter = ("status", "priority", "source", "organization", "reported_at")
    search_fields = ("address", "description", "reporter_phone", "reporter_name")
    date_hierarchy = "reported_at"
    inlines = [IncidentPhotoInline]
    readonly_fields = ("organization", "created_by", "city", "added", "resolved_at")
    raw_id_fields = ("duplicate_of",)
    actions = [
        _set_status("verified", "verificadas"),
        _set_status("resolved", "resueltas"),
        _set_status("duplicate", "duplicadas"),
        export_csv,
    ]
    fieldsets = (
        (None, {"fields": ("kinds", "priority", "status", "location", "address", "description")}),
        ("Vecino", {"fields": ("reporter_name", "reporter_phone", "raw_text", "reported_at", "source")}),
        ("Control", {"fields": ("organization", "city", "created_by", "added", "resolved_at", "duplicate_of")}),
    )

    @admin.display(description="Qué cayó")
    def kinds_display(self, incident):
        return incident.kinds_display

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("created_by")
        if request.user.is_superuser:
            return queryset
        organization = operator_organization(request.user)
        return queryset.filter(organization=organization) if organization else queryset.none()

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        # A superuser without an operator profile picks the organization by hand.
        if request.user.is_superuser and operator_organization(request.user) is None:
            fields = tuple(f for f in fields if f != "organization")
        return fields

    def has_add_permission(self, request):
        if not super().has_add_permission(request):
            return False
        return request.user.is_superuser or operator_organization(request.user) is not None

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
            organization = operator_organization(request.user)
            if organization is not None:
                obj.organization = organization
        super().save_model(request, obj, form, change)


@admin.register(MunicipalityConfig)
class MunicipalityConfigAdmin(LeafletGeoAdmin):
    list_display = ("organization", "city", "map_zoom")


class OperatorProfileInline(admin.StackedInline):
    model = OperatorProfile
    can_delete = True
    verbose_name = "operador de denuncias"
    verbose_name_plural = "operador de denuncias"
    fk_name = "user"


class OperatorUserAdmin(UserAdmin):
    inlines = [*UserAdmin.inlines, OperatorProfileInline]


admin.site.unregister(User)
admin.site.register(User, OperatorUserAdmin)
