from django import forms

from core.models import (
    ASSET_TYPE_UNITS,
    AgriculturalAsset,
    AssetPhoto,
    ProjectMilestone,
    STRUCTURAL_ASSET_TYPES,
    VerificationRecord,
)


INPUT_CLASS = (
    "w-full border border-slate-200 rounded-md px-4 py-2.5 text-sm "
    "text-slate-800 focus:outline-none focus:border-emerald-900"
)


class AgriculturalAssetForm(forms.ModelForm):
    class Meta:
        model = AgriculturalAsset
        fields = [
            "title",
            "asset_type",
            "size",
            "location_general",
            "location_gps_coordinates",
            "lease_price",
            "billing_cycle",
            "viable_crops",
            "water_source_type",
            "electricity_access",
            "description",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "location_gps_coordinates": forms.TextInput(
                attrs={"placeholder": "Optional — e.g. -1.2921,36.8219"}
            ),
            "viable_crops": forms.TextInput(
                attrs={"placeholder": "Maize, Beans, Tomatoes, Onions"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        input_class = (
            "w-full border border-slate-200 rounded-md px-4 py-2.5 text-sm "
            "text-slate-800 focus:outline-none focus:border-emerald-900"
        )
        for name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update(
                    {"class": "border border-slate-200 rounded-md text-emerald-900"}
                )
            else:
                field.widget.attrs.update({"class": input_class})

        self.fields["size"].help_text = "Unit updates based on asset type selection."
        self.fields["water_source_type"].required = False
        self.fields["electricity_access"].required = False

    def clean(self):
        cleaned = super().clean()
        asset_type = cleaned.get("asset_type")
        viable_crops = cleaned.get("viable_crops", "").strip()
        water_source = cleaned.get("water_source_type")
        electricity = cleaned.get("electricity_access")

        if not viable_crops:
            self.add_error("viable_crops", "List viable crops or produce for this space.")

        if asset_type in STRUCTURAL_ASSET_TYPES:
            if not water_source:
                self.add_error(
                    "water_source_type",
                    "Water source is required for greenhouse, pond, and poultry listings.",
                )
            if electricity is None:
                self.add_error(
                    "electricity_access",
                    "Specify whether electricity access is available.",
                )

        if asset_type and asset_type in ASSET_TYPE_UNITS:
            cleaned["size_unit"] = ASSET_TYPE_UNITS[asset_type][0]

        lease_price = cleaned.get("lease_price")
        if lease_price is not None and lease_price <= 0:
            self.add_error("lease_price", "Lease price must be greater than zero.")

        return cleaned


class AssetPhotoForm(forms.ModelForm):
    class Meta:
        model = AssetPhoto
        fields = ["image", "caption", "is_primary"]
        widgets = {
            "caption": forms.TextInput(attrs={"placeholder": "Optional caption"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": INPUT_CLASS})


class ChiefStampForm(forms.Form):
    chief_authorization_file = forms.FileField(
        label="Chief authorization stamp",
        help_text="Upload the local chief authorization document (PDF or image).",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["chief_authorization_file"].widget.attrs.update({"class": INPUT_CLASS})


class SiteVisitRequestForm(forms.Form):
    preferred_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLASS}),
        label="Preferred date",
    )
    investor_note = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3, "class": INPUT_CLASS, "placeholder": "Optional message to the landowner"}),
        label="Message",
    )


class ScheduleVisitForm(forms.Form):
    scheduled_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLASS}),
        label="Visit date",
    )
    landowner_note = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 2, "class": INPUT_CLASS, "placeholder": "Optional note for the investor"}),
        label="Note",
    )


class DirectMessageForm(forms.Form):
    content = forms.CharField(
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2, "class": INPUT_CLASS, "placeholder": "Write your message…"}),
    )


class MpesaPaymentForm(forms.Form):
    phone_number = forms.CharField(
        max_length=20,
        label="M-Pesa phone number",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "07XX XXX XXX"}),
    )

    def clean_phone_number(self):
        phone = self.cleaned_data["phone_number"]
        digits = "".join(c for c in phone if c.isdigit())
        if len(digits) < 9:
            raise forms.ValidationError("Enter a valid Kenyan phone number.")
        return phone
