from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from tens.servicio.coordinacion import ROLES, TURNOS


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



class AltaFormulario(forms.Form):
    correo = forms.CharField(label="Correo", max_length=254)
    nombre = forms.CharField(label="Nombre", max_length=120)
    turno = forms.ChoiceField(label="Turno", choices=[(t, t) for t in TURNOS])
    rol = forms.ChoiceField(label="Rol", choices=[(r, r) for r in ROLES])


class UsuarioFormulario(forms.Form):
    """Usuario de Kaptus. Los cuatro como texto: las reglas y sus mensajes salen de `coordinacion.usuarios`. No hay más
    campos: lo que llegue de sobra (admin, museo, tester) no se lee."""
    correo = forms.CharField(max_length=254, required=False)
    nombre = forms.CharField(max_length=200, required=False)
    rol = forms.CharField(max_length=40, required=False)
    turno = forms.CharField(max_length=40, required=False)


class EdicionFormulario(forms.Form):
    nombre = forms.CharField(label="Nombre", max_length=120)
    turno = forms.ChoiceField(label="Turno", choices=[(t, t) for t in TURNOS])
    rol = forms.ChoiceField(label="Rol", choices=[(r, r) for r in ROLES])


class EscrituraFormulario(forms.Form):
    escritura = forms.ChoiceField(choices=[("si", "si"), ("no", "no")])


FORMATO_FILA = "pid;cama;ingreso;sexo;edad"
MAX_TEXTO_CENSO = 100_000


def filas_de_texto(texto: str) -> "list | None":
    """El textarea del censo de ensayo → filas para ensayo.reemplazar_censo. Una fila por línea:
    `pid;cama;ingreso;sexo;edad` (ingreso ISO con zona, sexo M o F o vacío, edad en años o vacía). None si alguna
    línea no calza (la validación fina la hace el censo: nada se guarda si una fila es mala)."""
    filas = []
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea:
            continue
        partes = [x.strip() for x in linea.split(";")]
        if len(partes) != 5:
            return None
        pid, cama, ingreso, sexo, edad = partes
        try:
            cama_n = int(cama)
            edad_n = None if edad == "" else int(edad)
        except ValueError:
            return None
        filas.append({"pid": pid, "cama": cama_n, "ingreso": ingreso, "sexo": sexo or None, "edad": edad_n})
    return filas or None
