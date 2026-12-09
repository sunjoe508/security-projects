from django import forms
from django.contrib.auth import get_user_model
from .models import IdentityRecord, VerificationSession, InvestigationCase

class IdentityRecordForm(forms.ModelForm):
    class Meta:
        model = IdentityRecord
        fields = ["reference_code", "given_name", "family_name", "date_of_birth", "registration_status"]
        widgets = {"date_of_birth": forms.DateInput(attrs={"type": "date"})}

class VerificationForm(forms.Form):
    identity = forms.ModelChoiceField(queryset=IdentityRecord.objects.none())
    method = forms.ChoiceField(choices=VerificationSession.METHOD_CHOICES)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["identity"].queryset = IdentityRecord.objects.all()

class CaseResolutionForm(forms.ModelForm):
    class Meta:
        model = InvestigationCase
        fields = ["status", "assigned_to", "resolution_code", "resolution_notes"]
        widgets = {"resolution_notes": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = get_user_model().objects.filter(is_staff=True).order_by("username")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("status") == "resolved" and not cleaned.get("resolution_code"):
            self.add_error("resolution_code", "Choose an outcome before resolving this case.")
        return cleaned
