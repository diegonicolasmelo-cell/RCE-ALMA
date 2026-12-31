"""Tablas del servidor Kaptus. Imitan las hojas de Logica.gs (tensColumnas) con las diferencias deliberadas
del plan: dos horas por registro (recibido_en, cursor_en), PIN con hash de Django y archivado_en en el registro.
Sin nombre, RUT, edad exacta ni diagnóstico de paciente (salvo CensoEnsayo, que imita la fuente ficticia de ensayo)."""
from django.db import models
from django.db.models.functions import Lower


class Registro(models.Model):
    id = models.CharField(primary_key=True, max_length=64)
    pid = models.CharField(max_length=64)
    cama = models.FloatField()
    tipo = models.CharField(max_length=16)
    hora_control = models.DateTimeField()
    temp_c = models.FloatField(null=True, blank=True)
    clase = models.CharField(max_length=16, null=True, blank=True)
    ml = models.IntegerField(null=True, blank=True)
    detalle = models.CharField(max_length=60, null=True, blank=True)  # qué fue la pérdida OTRA (R6); a lo más 40
    no_medida = models.CharField(max_length=200, null=True, blank=True)
    obs = models.CharField(max_length=400, null=True, blank=True)
    autor = models.CharField(max_length=254, blank=True, default="")
    corrige = models.CharField(max_length=64, null=True, blank=True)
    anulado = models.BooleanField(default=False)
    motivo = models.CharField(max_length=400, null=True, blank=True)
    recibido_en = models.DateTimeField()
    cursor_en = models.DateTimeField(db_index=True)
    revisar = models.BooleanField(default=False)
    archivado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["pid"])]


class Paciente(models.Model):
    pid = models.CharField(primary_key=True, max_length=64)
    cama = models.FloatField()
    ingreso = models.DateTimeField()
    sexo = models.CharField(max_length=1, null=True, blank=True)
    rango_edad = models.CharField(max_length=16, blank=True, default="")
    ocupando = models.BooleanField(default=True)
    visto_en = models.DateTimeField()
    # Posición en la hoja CENSO de Logica.gs: primero las filas del último origen (en su orden), después los que ya
    # no aparecen (en su orden anterior). Desempata pacientes con la misma cama, como el sort estable de JS.
    orden = models.IntegerField(default=0)


class CensoEnsayo(models.Model):
    """Origen ficticio del censo (imita lo que entregaría el RCE). Solo datos de ensayo."""
    pid = models.CharField(max_length=64)
    cama = models.FloatField()
    ingreso = models.DateTimeField()
    sexo = models.CharField(max_length=1, null=True, blank=True)
    edad = models.FloatField(null=True, blank=True)


class Persona(models.Model):
    correo = models.EmailField(max_length=254, unique=True)
    nombre = models.CharField(max_length=120)
    turno = models.CharField(max_length=16)
    rol = models.CharField(max_length=16, default="TENS")
    estado = models.CharField(max_length=16, default="ACTIVA")
    pin = models.CharField(max_length=256, blank=True, default="")  # hash de Django, nunca el PIN
    fallos = models.IntegerField(default=0)
    bloqueada = models.BooleanField(default=False)
    codigo_huella = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(correo=Lower("correo")), name="persona_correo_minusculas")]
        permissions = [("administrar", "Administrar dotación, códigos y configuración")]

    def save(self, *args, **kwargs):
        self.correo = (self.correo or "").strip().lower()
        super().save(*args, **kwargs)


class Sesion(models.Model):
    huella = models.CharField(max_length=128, unique=True)
    persona = models.ForeignKey(Persona, on_delete=models.CASCADE, related_name="sesiones")
    abierta = models.DateTimeField()
    vence = models.DateTimeField()
    equipo = models.CharField(max_length=200, blank=True, default="")
    cerrada = models.DateTimeField(null=True, blank=True)


class Ajuste(models.Model):
    clave = models.CharField(primary_key=True, max_length=100)
    valor = models.TextField(blank=True, default="")


class Auditoria(models.Model):
    en = models.DateTimeField()
    quien = models.CharField(max_length=254, blank=True, default="")
    accion = models.CharField(max_length=64)
    detalle = models.TextField(blank=True, default="")


class Candado(models.Model):
    """Una sola fila (id=1), creada en la migración: select_for_update().get(pk=1) serializa las escrituras."""
    id = models.IntegerField(primary_key=True, default=1)


class Intento(models.Model):
    """Una fila por intento contado por el límite (diferencia 6): `p:o:<origen>` (toda petición), `f:o:<origen>` y
    `f:c:#<sha256 del correo>` (fallos de entrar/activar) y `a:<motivo>|<origen>` (deduplica la auditoría «limite»). Vive en la base para valer entre procesos de Passenger; se borra a
    las 24 h (limite.limpiar). Nunca guarda un PIN ni un código."""
    clave = models.CharField(max_length=200, db_index=True)
    en = models.DateTimeField(db_index=True)

    class Meta:
        # El conteo filtra por clave y rango de en: con la UCI detrás de un NAT, p:o:<ip> junta decenas de miles de
        # filas al día y el índice de clave solo no basta.
        indexes = [models.Index(fields=["clave", "en"], name="tens_intento_clave_en")]


class Pertenencia(models.Model):
    """Hoja PERTENENCIAS de Logica.gs (R27–R35): una fila por versión de la lista de un paciente o por la entrega al
    egreso. Solo se agregan; nada se archiva ni se borra (Logica.gs tampoco). `correo` (normalizado) es del autor y
    nunca sale a los teléfonos. `orden` es la posición en la hoja (orden de llegada), asignada bajo el candado."""
    id = models.CharField(primary_key=True, max_length=64)
    pid = models.CharField(max_length=64)
    cama = models.FloatField()
    version = models.IntegerField()
    tipo = models.CharField(max_length=16)  # VERSION | ENTREGA
    texto = models.TextField(blank=True, default="")
    entrega = models.TextField(blank=True, default="")  # JSON.stringify de [{item, entregado, a}] o ""
    recibe = models.CharField(max_length=40, blank=True, default="")
    anticipada = models.BooleanField(default=False)
    cerrada = models.BooleanField(default=False)
    previo = models.CharField(max_length=64, null=True, blank=True)
    autor = models.CharField(max_length=254, blank=True, default="")
    correo = models.CharField(max_length=254, blank=True, default="")
    escrito_en = models.DateTimeField()
    en = models.DateTimeField()
    orden = models.BigIntegerField(unique=True)

    class Meta:
        # Bajo el candado cada pid recibe versiones 1, 2, 3…: nunca se repiten (y sirve de índice por pid).
        constraints = [models.UniqueConstraint(fields=["pid", "version"], name="tens_pertenencia_pid_version")]


class Estadia(models.Model):
    """Quién ocupó cada cama y desde cuándo (R5): una fila por pid y cama, abierta mientras el censo lo ve ahí.
    La escribe solo `censo.refrescar`, bajo el candado. `hasta` vacío = sigue en esa cama. Sin nombre ni RUT."""
    pid = models.CharField(max_length=64)
    cama = models.FloatField()
    desde = models.DateTimeField()
    hasta = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["cama", "desde"], name="tens_estadia_cama_desde")]
