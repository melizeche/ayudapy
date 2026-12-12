"""Reports of fallen trees, wires and poles that municipal operators load.

The reports reach the municipality by WhatsApp. Operators copy them into
AyudaPY, and the coordination map shows where they pile up. Everything here is
private to the operators of each organization: none of it goes through the
public API that the website and the mobile apps use.
"""
from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.core.exceptions import ValidationError
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from simple_history.models import HistoricalRecords

from core.utils import city_to_code, create_thumbnail

THUMBNAIL_BASEWIDTH = 500


class MunicipalityConfig(models.Model):
    """Where an organization works: the city of its reports and where its maps open."""

    organization = models.OneToOneField(
        "org.Organization", verbose_name="Organización", related_name="municipality",
        on_delete=models.CASCADE,
    )
    city = models.CharField("Ciudad", max_length=50, help_text="Por ejemplo: Asunción")
    map_center = models.PointField("Centro del mapa", srid=4326)
    map_zoom = models.PositiveSmallIntegerField("Zoom del mapa", default=13)

    class Meta:
        verbose_name = "configuración de municipalidad"
        verbose_name_plural = "configuraciones de municipalidades"

    def __str__(self):
        return f"{self.organization} ({self.city})"


class OperatorProfile(models.Model):
    """Ties a user to the organization whose reports they load and see."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name="Usuario", related_name="operator_profile",
        on_delete=models.CASCADE,
    )
    organization = models.ForeignKey(
        "org.Organization", verbose_name="Organización", related_name="operators",
        on_delete=models.CASCADE,
    )

    class Meta:
        verbose_name = "perfil de operador"
        verbose_name_plural = "perfiles de operadores"

    def __str__(self):
        return f"{self.user} ({self.organization})"


class Incident(models.Model):
    KIND_TREE = "tree"
    KIND_WIRES = "wires"
    KIND_POLE = "pole"
    KIND_CHOICES = [
        (KIND_TREE, "Árbol"),
        (KIND_WIRES, "Cables"),
        (KIND_POLE, "Columna"),
    ]

    PRIORITY_CHOICES = [
        ("blocks_street", "Corta la calle"),
        ("on_property", "Sobre casa o auto"),
        ("sidewalk", "En la vereda"),
        ("other", "Otra"),
    ]

    STATUS_NEW = "new"
    STATUS_RESOLVED = "resolved"
    STATUS_DUPLICATE = "duplicate"
    STATUS_CHOICES = [
        (STATUS_NEW, "Nueva"),
        ("verified", "Verificada"),
        ("assigned", "Asignada"),
        ("in_progress", "En curso"),
        (STATUS_RESOLVED, "Resuelta"),
        (STATUS_DUPLICATE, "Duplicada"),
        ("rejected", "Descartada"),
    ]
    OPEN_STATUSES = ["new", "verified", "assigned", "in_progress"]

    SOURCE_CHOICES = [
        ("whatsapp", "WhatsApp"),
        ("phone", "Llamada"),
        ("field", "En la calle"),
        ("other", "Otro"),
    ]

    # How much each report heats the map. Fallen wires or poles may be live.
    PRIORITY_WEIGHTS = {"blocks_street": 0.8, "on_property": 0.7, "sidewalk": 0.4, "other": 0.3}
    DANGEROUS_KINDS = {KIND_WIRES, KIND_POLE}
    PRIORITY_RANK = {"other": 0, "sidewalk": 1, "on_property": 2, "blocks_street": 3}

    organization = models.ForeignKey(
        "org.Organization", verbose_name="Organización", related_name="incidents",
        on_delete=models.PROTECT,
    )
    kinds = ArrayField(
        models.CharField(max_length=10, choices=KIND_CHOICES),
        verbose_name="Qué cayó",
        help_text="Uno o más: un árbol suele arrastrar cables o una columna",
    )
    location = models.PointField("Ubicación", srid=4326)
    address = models.CharField(
        "Dirección o referencia", max_length=400, blank=True,
        help_text="Como la dio el vecino, por ejemplo: frente a la despensa San Juan",
    )
    city = models.CharField("Ciudad", max_length=50, blank=True, default="", editable=False)
    city_code = models.CharField(max_length=50, blank=True, default="", editable=False)
    description = models.TextField("Descripción", max_length=2000, blank=True)
    raw_text = models.TextField(
        "Mensaje original", max_length=5000, blank=True,
        help_text="El mensaje de WhatsApp tal como se pegó",
    )
    reporter_name = models.CharField("Nombre del vecino", max_length=200, blank=True)
    reporter_phone = models.CharField("Teléfono del vecino", max_length=30, blank=True)
    priority = models.CharField("Prioridad", max_length=20, choices=PRIORITY_CHOICES, default="other")
    status = models.CharField(
        "Estado", max_length=20, choices=STATUS_CHOICES, default=STATUS_NEW, db_index=True,
    )
    source = models.CharField("Origen", max_length=20, choices=SOURCE_CHOICES, default="whatsapp")
    duplicate_of = models.ForeignKey(
        "self", verbose_name="Duplicada de", related_name="duplicates",
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Cargada por", related_name="incidents",
        on_delete=models.PROTECT, null=True, blank=True,
    )
    reported_at = models.DateTimeField("Hora del mensaje", default=timezone.now, db_index=True)
    added = models.DateTimeField("Cargada", auto_now_add=True, db_index=True)
    resolved_at = models.DateTimeField("Resuelta", null=True, blank=True)
    active = models.BooleanField(default=True, db_index=True)
    # The reporter's details stay out of the history, so deleting them deletes them.
    history = HistoricalRecords(excluded_fields=["reporter_name", "reporter_phone", "raw_text"])

    class Meta:
        verbose_name = "denuncia"
        verbose_name_plural = "denuncias"
        ordering = ["-reported_at"]
        indexes = [GinIndex(fields=["kinds"], name="incident_kinds_gin")]
        permissions = [("assign_incident", "Puede asignar denuncias a cuadrillas")]

    def __str__(self):
        return f"<Denuncia #{self.pk} - {self.kinds_display}>"

    def clean(self):
        super().clean()
        if not self.kinds:
            raise ValidationError({"kinds": "Marcá al menos una opción."})

    def save(self, *args, **kwargs):
        # The city comes from the organization: no geocoder call while loading
        # reports in the middle of a storm.
        municipality = getattr(self.organization, "municipality", None)
        if municipality and not self.city:
            self.city = municipality.city
            self.city_code = city_to_code(municipality.city)
        self.reporter_phone = self.reporter_phone.replace(" ", "")
        if self.status == self.STATUS_RESOLVED and not self.resolved_at:
            self.resolved_at = timezone.now()
        elif self.status != self.STATUS_RESOLVED:
            self.resolved_at = None
        if "update_fields" in kwargs and kwargs["update_fields"] is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"resolved_at"}
        return super().save(*args, **kwargs)

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES

    @property
    def weight(self):
        if self.DANGEROUS_KINDS.intersection(self.kinds or []):
            return 1.0
        return self.PRIORITY_WEIGHTS.get(self.priority, 0.3)

    @property
    def kinds_display(self):
        labels = dict(self.KIND_CHOICES)
        return ", ".join(labels.get(kind, kind) for kind in self.kinds or [])

    def raise_priority(self, priority):
        """Keep the more urgent of the current priority and ``priority``."""
        if self.PRIORITY_RANK.get(priority, 0) > self.PRIORITY_RANK.get(self.priority, 0):
            self.priority = priority
            return True
        return False


def photo_path(instance, filename):
    filename = filename.replace(" ", "_")
    stamp = timezone.now().strftime("%Y%m%d%H%M%S")
    return f"denuncias/{instance.incident_id}_{stamp}_{filename}"


class IncidentPhoto(models.Model):
    KIND_CHOICES = [("report", "De la denuncia"), ("after", "Después de resolver")]

    incident = models.ForeignKey(
        Incident, verbose_name="Denuncia", related_name="photos", on_delete=models.CASCADE,
    )
    image = models.ImageField("Foto", upload_to=photo_path)
    kind = models.CharField("Tipo", max_length=10, choices=KIND_CHOICES, default="report")
    added = models.DateTimeField("Agregada", auto_now_add=True)

    class Meta:
        verbose_name = "foto de denuncia"
        verbose_name_plural = "fotos de denuncias"
        ordering = ["added"]

    def __str__(self):
        return f"Foto de la denuncia #{self.incident_id}"

    @property
    def thumb_url(self):
        root, extension = self.image.url.rsplit(".", 1) if "." in self.image.url else (self.image.url, "")
        return f"{root}_th.{extension}" if extension else self.image.url


@receiver(post_save, sender=IncidentPhoto)
def photo_thumbnail(sender, instance, created, **kwargs):
    if created and instance.image:
        create_thumbnail(instance.image.path, THUMBNAIL_BASEWIDTH)
