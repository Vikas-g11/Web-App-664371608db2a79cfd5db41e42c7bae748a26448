from django import forms
import re

class CreateOrderForm(forms.Form):

    first_name = forms.CharField()
    last_name = forms.CharField()
    phone_number = forms.CharField()

    requires_delivery = forms.ChoiceField(
        choices=[
            ("0", False),
            ("1", True),
        ],
    )


    delivery_address = forms.CharField(required=False)

    payment_on_get = forms.ChoiceField(
        choices=[
            ("0", 'False'),
            ("1", 'True'),
        ],
    )

    def clean_phone_number(self):
        data = self.cleaned_data['phone_number']

        if not data.isdigit():
            raise forms.ValidationError("Phone number must contain digits only")

        pattern = re.compile(r'^\d{10}$')
        if not pattern.match(data):
            raise forms.ValidationError("Invalid phone number format")

        return data

    def clean(self):
        cleaned_data = super().clean()

        if cleaned_data.get('requires_delivery') == "1" and not cleaned_data.get('delivery_address'):
            self.add_error('delivery_address', 'Please provide a delivery address')

        return cleaned_data