from django.contrib.auth.models import User
from django.contrib.gis.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from simple_history.models import HistoricalRecords

from core.geocoding import update_city

DEP = (
    (0, "Asuncion"),
    (1, "Alto Paraguay"),
    (2, "Alto Paraná"),
    (3, "Amambay"),
    (4, "Boquerón"),
    (5, "Caaguazú"),
    (6, "Caazapá"),
    (7, "Canindeyú"),
    (8, "Central"),
    (9, "Concepción"),
    (10, "Cordillera"),
    (11, "Guairá"),
    (12, "Itapúa"),
    (13, "Misiones"),
    (14, "Ñeembucú"),
    (15, "Paraguarí"),
    (16, "Presidente Hayes"),
    (17, "San Pedro"),
)


class BaseResource(models.Model):
    location = models.PointField("Ubicación", srid=4326,)
    address = models.CharField(
        "Dirección",
        help_text="Dirección, ciudad, barrio, referencias, o cómo llegar",
        max_length=400,
        blank=False,
        null=True,
    )
    city = models.CharField(max_length=30, blank=True, default="", editable=False)
    city_code = models.CharField(max_length=30, blank=True, default="", editable=False)
    active = models.BooleanField(default=True, db_index=True)
    added = models.DateTimeField(
        "Agregado", auto_now_add=True, null=True, blank=True, db_index=True
    )
    history = HistoricalRecords(inherit=True)

    def save(self, *args, **kwargs):
        update_city(self)
        # `phone` is declared by the concrete subclasses, and may be optional.
        phone = getattr(self, "phone", None)
        if phone:
            self.phone = phone.replace(" ", "")
        return super().save(*args, **kwargs)

    class Meta:
        abstract = True


# Organization represents ...


class Organization(models.Model):
    name = models.CharField("Nombre de la Organización", max_length=200)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Organización"
        verbose_name = "Organizaciones"

# Donation Center represents an establishment where the user with needs could go to
# receive some help.


class DonationCenterQuerySet(models.QuerySet):
    def visible(self):
        """Active centers whose campaign has not ended."""
        return self.filter(active=True).filter(
            models.Q(end_date__isnull=True) | models.Q(end_date__gte=timezone.localdate())
        )


class DonationCenter(models.Model):
    name = models.CharField("Nombre del lugar", max_length=200)
    description = models.TextField(
        "Descripción",
        help_text="Qué donaciones reciben y cualquier información útil antes de llevarlas",
        blank=True,
        default="",
    )
    contact_name = models.CharField(
        "Persona de contacto",
        help_text="Persona o institución responsable del centro",
        max_length=200,
        blank=True,
        default="",
    )
    phone = models.CharField("Teléfono de contacto", max_length=30, blank=True, null=True)
    schedule = models.CharField(
        "Horario",
        help_text="Días y horas en que reciben donaciones",
        max_length=200,
        blank=True,
        default="",
    )
    source_url = models.URLField(
        "Fuente",
        help_text="Enlace a la publicación o anuncio original",
        max_length=500,
        blank=True,
        default="",
    )
    end_date = models.DateField(
        "Fecha de fin",
        help_text="Último día en que reciben donaciones. Después de esa fecha el centro deja de mostrarse en el mapa",
        blank=True,
        null=True,
    )
    location = models.PointField("Ubicación", srid=4326,)
    address = models.CharField(
        "Dirección",
        help_text="Dirección, ciudad, barrio, referencias, o cómo llegar",
        max_length=400,
        blank=False,
        null=True,
    )
    city = models.CharField(max_length=30, blank=True, default="", editable=False)
    city_code = models.CharField(max_length=30, blank=True, default="", editable=False)
    active = models.BooleanField(default=True, db_index=True)
    added = models.DateTimeField(
        "Agregado", auto_now_add=True, null=True, blank=True, db_index=True
    )
    history = HistoricalRecords()

    objects = DonationCenterQuerySet.as_manager()

    @property
    def is_expired(self):
        return self.end_date is not None and self.end_date < timezone.localdate()

    def save(self, *args, **kwargs):
        update_city(self)
        if self.phone:
            self.phone = self.phone.replace(" ", "")
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"<Centro #{self.id} - {self.name}> - {self.city}"

    class Meta:
        verbose_name = "Centro de Donación"
        verbose_name_plural = "Centros de Donación"


# Profile a model to represents volunteers.

class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    name = models.CharField("Nombre", max_length=200)
    phone = models.CharField("Teléfono de contacto", max_length=30)
    birth_date = models.DateField(null=True, blank=True)
    location = models.PointField("Ubicación", srid=4326,)
    department = models.PositiveSmallIntegerField(choices=DEP)
    address = models.CharField(
        "Dirección",
        help_text="Dirección, ciudad, barrio, referencias, o cómo llegar",
        max_length=400,
        blank=False,
        null=True,
    )
    city = models.CharField(max_length=30, blank=True, default="", editable=False)
    city_code = models.CharField(max_length=30, blank=True, default="", editable=False)
    active = models.BooleanField(default=True, db_index=True)
    added = models.DateTimeField(
        "Agregado", auto_now_add=True, null=True, blank=True, db_index=True
    )

    def save(self, *args, **kwargs):
        update_city(self)
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Voluntario"


class Pool(BaseResource):
    name = models.CharField("Nombre y Apellido", max_length=200, help_text="Nombre de la persona encargada")
    phone = models.CharField("Teléfono de contacto", max_length=30)
    info = models.TextField("Información", help_text="Cantidad de litros o dimensiones, ¿es una piscina o un reservorio?, etc...", blank=True, null=True)

    def __str__(self):
        return f"<Piscina #{self.id} - {self.name}> - {self.city}"
