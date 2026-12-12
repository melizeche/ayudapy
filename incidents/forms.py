from django import forms
from django.contrib.gis.geos import Point

from incidents.models import Incident
from incidents.parsing import in_paraguay

MAX_PHOTOS = 6
MAX_PHOTO_BYTES = 8 * 1024 * 1024


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleImageInput(attrs={"accept": "image/*", "multiple": True}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        if len(files) > MAX_PHOTOS:
            raise forms.ValidationError(f"Podés subir hasta {MAX_PHOTOS} fotos por vez.")
        cleaned = []
        for file in files:
            if file.size > MAX_PHOTO_BYTES:
                raise forms.ValidationError("Cada foto puede pesar hasta 8 MB.")
            cleaned.append(super().clean(file, initial))
        return cleaned


class IncidentForm(forms.ModelForm):
    kinds = forms.MultipleChoiceField(
        label="Qué cayó", choices=Incident.KIND_CHOICES, widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "Marcá al menos una opción."},
    )
    latitude = forms.FloatField(widget=forms.HiddenInput, error_messages={"required": "Marcá la ubicación en el mapa."})
    longitude = forms.FloatField(widget=forms.HiddenInput, error_messages={"required": "Marcá la ubicación en el mapa."})
    reported_at = forms.DateTimeField(
        label="Hora del mensaje", required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local", "class": "input"}, format="%Y-%m-%dT%H:%M"),
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"],
    )
    photos = MultipleImageField(label="Fotos", required=False)

    class Meta:
        model = Incident
        fields = [
            "raw_text", "kinds", "priority", "address", "description",
            "reporter_name", "reporter_phone", "reported_at", "source",
        ]
        widgets = {
            "raw_text": forms.Textarea(attrs={"rows": 5, "class": "textarea", "autofocus": True,
                                            "placeholder": "Pegá acá el mensaje de WhatsApp, con el link de la ubicación"}),
            "description": forms.Textarea(attrs={"rows": 3, "class": "textarea"}),
            "address": forms.TextInput(attrs={"class": "input"}),
            "reporter_name": forms.TextInput(attrs={"class": "input"}),
            "reporter_phone": forms.TextInput(attrs={"class": "input", "inputmode": "tel"}),
        }

    def clean(self):
        cleaned = super().clean()
        lat, lng = cleaned.get("latitude"), cleaned.get("longitude")
        if lat is not None and lng is not None and not in_paraguay(lat, lng):
            self.add_error("latitude", "La ubicación tiene que estar en Paraguay.")
        return cleaned

    def save(self, commit=True):
        incident = super().save(commit=False)
        incident.location = Point(self.cleaned_data["longitude"], self.cleaned_data["latitude"], srid=4326)
        if not self.cleaned_data.get("reported_at"):
            incident.reported_at = Incident._meta.get_field("reported_at").get_default()
        if commit:
            incident.save()
        return incident


class MergeForm(forms.Form):
    """What a second report of the same tree adds to the first one."""

    raw_text = forms.CharField(required=False, max_length=5000)
    kinds = forms.MultipleChoiceField(choices=Incident.KIND_CHOICES, required=False)
    priority = forms.ChoiceField(choices=Incident.PRIORITY_CHOICES, required=False)
    photos = MultipleImageField(required=False)


class StatusForm(forms.Form):
    status = forms.ChoiceField(choices=Incident.STATUS_CHOICES)
