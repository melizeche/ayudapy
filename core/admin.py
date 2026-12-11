from django.contrib import admin
from leaflet.admin import LeafletGeoAdmin

from .models import (
    Category,
    Emergency,
    EmergencyContact,
    HelpRequest,
    FrequentAskedQuestion,
)


def unresolve(modeladmin, request, queryset):
    queryset.update(resolved=False)


def resolve(modeladmin, request, queryset):
    queryset.update(resolved=True)


def deactivate(modeladmin, request, queryset):
    queryset.update(active=False)


def activate(modeladmin, request, queryset):
    queryset.update(active=True)


class HelpRequestAdmin(LeafletGeoAdmin):
    list_display = (
        "__str__",
        "id",
        "name",
        "phone",
        "resolved",
        "active",
        "title",
        "message",
        "upvotes",
        "downvotes",
    )
    search_fields = ["=id", "title", "message", "name", "phone"]
    actions = [resolve, unresolve, deactivate, activate]


resolve.short_description = "Marcar pedidos seleccionados como resueltos"
unresolve.short_description = "Marcar pedidos seleccionados como NO resueltos"
deactivate.short_description = "Marcar pedidos seleccionados como inactivos"
activate.short_description = "Marcar pedidos seleccionados como activos"


admin.site.register(HelpRequest, HelpRequestAdmin)


class FrequentAskedQuestionAdmin(admin.ModelAdmin):
    """
    Customize admin's FAQ change list page for easier management
    """
    list_display = ('question', 'order', 'active')
    search_fields = ['question']
    list_filter = ['active']


# FAQ model registration & applied customization
admin.site.register(FrequentAskedQuestion, FrequentAskedQuestionAdmin)
admin.site.register(Category)


class EmergencyContactInline(admin.TabularInline):
    model = EmergencyContact
    fields = ("group", "name", "number", "whatsapp", "order")
    extra = 1
    verbose_name = "número de esta emergencia"
    verbose_name_plural = "números de esta emergencia (los generales se cargan en Números de emergencia)"


class EmergencyAdmin(LeafletGeoAdmin):
    list_display = ("name", "start", "end", "active", "page_link")
    list_filter = ("active",)
    search_fields = ("name", "cities")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [EmergencyContactInline]
    fieldsets = (
        (None, {"fields": ("name", "slug", "description", "active")}),
        ("Botón en la página principal", {"fields": ("button_text", "button_subtitle")}),
        ("Pedidos que se muestran", {
            "description": "Pedidos abiertos hechos entre el inicio y el fin, dentro de la zona "
                           "marcada en el mapa o en alguna de las ciudades.",
            "fields": ("start", "end", "area", "cities"),
        }),
    )

    @admin.display(description="Página")
    def page_link(self, obj):
        from django.utils.html import format_html

        return format_html('<a href="{}" target="_blank">ver</a>', obj.get_absolute_url())


class EmergencyContactAdmin(admin.ModelAdmin):
    list_display = ("number", "name", "whatsapp", "emergency", "group", "order")
    list_filter = (("emergency", admin.EmptyFieldListFilter), "emergency")
    search_fields = ("name", "number", "group")


admin.site.register(Emergency, EmergencyAdmin)
admin.site.register(EmergencyContact, EmergencyContactAdmin)
