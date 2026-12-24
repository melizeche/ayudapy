from django import forms
from leaflet.forms.widgets import LeafletWidget
from django.core.exceptions import NON_FIELD_ERRORS

from .models import DonationCenter

class DonationForm(forms.ModelForm):
    class Meta:
        model = DonationCenter
        fields = (
            "name",
            "description",
            "contact_name",
            "phone",
            "schedule",
            "location",
            "address",
            "source_url",
            "end_date",
        )
        widgets = {
            "location": LeafletWidget(),
            "name": forms.TextInput(attrs={"class": "input"}),
            "phone": forms.TextInput(attrs={"class": "input", "type": "tel"}),
            "address": forms.TextInput(attrs={"class": "input"}),
            "description": forms.Textarea(attrs={"class": "textarea", "rows": 4}),
            "contact_name": forms.TextInput(attrs={"class": "input"}),
            "schedule": forms.TextInput(attrs={"class": "input"}),
            "source_url": forms.URLInput(attrs={"class": "input"}),
            "end_date": forms.DateInput(attrs={"class": "input", "type": "date"}, format="%Y-%m-%d"),
        }
        error_messages = {
            NON_FIELD_ERRORS: {
                'unique_together': "Registro ya ingresado, no puede duplicar mismo pedido.",
            }
        }
