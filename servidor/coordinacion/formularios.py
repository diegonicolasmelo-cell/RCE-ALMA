from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError


class EntrarFormulario(forms.Form):
    correo = forms.CharField(label="Correo", max_length=254)
    contrasena = forms.CharField(label="Contraseña", max_length=128, strip=False, widget=forms.PasswordInput)


class CodigoFormulario(forms.Form):
    codigo = forms.RegexField(label="Código de 6 dígitos", regex=r"^[0-9]{6}$", max_length=6,
                              widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code"}))


class InvitacionFormulario(CodigoFormulario):
    contrasena = forms.CharField(label="Contraseña nueva", max_length=128, strip=False,
                                 widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    contrasena2 = forms.CharField(label="Repite la contraseña", max_length=128, strip=False,
                                  widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    field_order = ["contrasena", "contrasena2", "codigo"]

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario = usuario

    def clean(self):
        datos = super().clean()
        a, b = datos.get("contrasena"), datos.get("contrasena2")
        if a and b:
            if a != b:
                raise ValidationError("Las contraseñas no coinciden.")
            validate_password(a, user=self.usuario)
        return datos
