
from django import forms
from .models import Advertisement


class AdvertisementForm(forms.ModelForm):

    class Meta:
        model = Advertisement

        fields = [
            "title",
            "description",
            "image",
            "destination_url",
            "placement",
            "target_audience",
            "starts_at",
            "ends_at",
            "is_active",
        ]

        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "Example: Learn Power Platform",
            }),

            "description": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Short advertisement description",
            }),

            "destination_url": forms.URLInput(attrs={
                "placeholder": "https://example.com",
            }),

            "starts_at": forms.DateTimeInput(attrs={
                "type": "datetime-local",
            }, format="%Y-%m-%dT%H:%M"),

            "ends_at": forms.DateTimeInput(attrs={
                "type": "datetime-local",
            }, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["starts_at"].input_formats = [
            "%Y-%m-%dT%H:%M"
        ]

        self.fields["ends_at"].input_formats = [
            "%Y-%m-%dT%H:%M"
        ]

        for field in self.fields.values():
            field.widget.attrs["class"] = "ad-form-control"
