"""PIN y sesiones del celular (decisiones 1 y 2 del plan de la etapa 4). Viven en la base `default`, no en la
clínica: el PIN no se muda desde MOVIL_USUARIOS (allí había sal y hash de Apps Script, que no se copian) y cada
persona lo define de nuevo. Nunca se guarda un PIN ni un token en claro."""
from django.db import models


class Credencial(models.Model):
    """El PIN de una persona de la dotación (MOVIL_USUARIOS), con el cifrado de contraseñas de Django más la
    pimienta `MOVIL_PIMIENTA`, y su contador de fallos seguidos (al 5.º, bloqueo de 15 minutos)."""
    correo = models.CharField(max_length=254, unique=True)
    pin_hash = models.CharField(max_length=256, blank=True, default="")
    fallos = models.PositiveIntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)
    actualizado = models.DateTimeField(null=True, blank=True)
    # PIN temporal emitido por coordinación (`movil_pin_temporal`, revisión G2): `pin_hash` es el del temporal, no
    # sirve para entrar y solo vale como `pinActual` de definirPin hasta `temporal_vence`.
    temporal = models.BooleanField(default=False)
    temporal_vence = models.DateTimeField(null=True, blank=True)


class Sesion(models.Model):
    """Una sesión abierta por `login`: solo la huella SHA-256 del token. Vence en el próximo corte de turno."""
    huella = models.CharField(max_length=64, unique=True)
    correo = models.CharField(max_length=254, db_index=True)
    creada = models.DateTimeField()
    vence = models.DateTimeField(db_index=True)
    # Bloque 4a: una sesión abierta en la pantalla del RCE (cookie HttpOnly, nunca en el cuerpo) se cierra a los
    # 15 minutos sin uso; `ultimo_uso` lo mueven el aviso de actividad de la pantalla y las peticiones con uso.
    pantalla = models.BooleanField(default=False)
    ultimo_uso = models.DateTimeField(null=True, blank=True)


class Pase(models.Model):
    """Un pase del login (`pau_crearPase` de svc_pautas.gs): lo reciben Supervisión, Coordinación y los
    administradores, dura 90 días y se exige en las pautas (rol SUPERV…/COORD… vigente en la dotación) y en la
    auditoría (marca «admin» vigente). Como Diego, solo se guarda su huella SHA-256; `rol` y `nombre` son los del
    momento del login (el rol se vuelve a mirar en la dotación en cada uso)."""
    huella = models.CharField(max_length=64, unique=True)
    correo = models.CharField(max_length=254, db_index=True)
    rol = models.CharField(max_length=100, blank=True, default="")
    nombre = models.CharField(max_length=200, blank=True, default="")
    creado = models.DateTimeField()
    vence = models.DateTimeField(db_index=True)


class CodigoCorreo(models.Model):
    """Un pedido de código por correo para crear o recuperar la clave (`movil/codigo.py`, MOVIL_CODIGO_CORREO). Siempre
    fila nueva; la petición solo la deja PENDIENTE (también con un correo ajeno a la unidad) y el cron del minuto la
    toma, guarda el hash del código y lo envía. Nunca el código en claro. Se purga a las 24 h."""
    PENDIENTE, TOMADO, ENVIADO, USADO, ANULADO, FALLIDO = (
        "pendiente", "tomado", "enviado", "usado", "anulado", "fallido")
    ABIERTOS = (PENDIENTE, TOMADO, ENVIADO)

    correo = models.CharField(max_length=254, db_index=True)
    pedido_en = models.DateTimeField(db_index=True)
    estado = models.CharField(max_length=12, default=PENDIENTE, db_index=True)
    tomado_en = models.DateTimeField(null=True, blank=True)
    envios = models.PositiveIntegerField(default=0)   # intentos de envío; también dice qué tanda la tiene tomada
    codigo_hash = models.CharField(max_length=256, blank=True, default="")
    vence = models.DateTimeField(null=True, blank=True)
    fallos = models.PositiveIntegerField(default=0)   # intentos gastados: se descuentan antes de verificar
    usado_en = models.DateTimeField(null=True, blank=True)


class LlaveHuella(models.Model):
    """La llave pública de un teléfono donde esta persona activó la huella o Face ID (`movil/huella.py`, MOVIL_HUELLA). No hay
    dato biométrico: la huella no sale del teléfono. Quitarla es borrar la fila."""
    correo = models.CharField(max_length=254, db_index=True)
    credencial_sha = models.CharField(max_length=64, unique=True)   # el id puede pasar de lo que cabe en un índice
    credencial_id = models.TextField()
    publica = models.BinaryField()
    contador = models.BigIntegerField(default=0)
    copiable = models.BooleanField(default=False)   # el teléfono la copia a otros de la misma cuenta (iCloud)
    rp_id = models.CharField(max_length=253)
    equipo = models.CharField(max_length=40)
    clave_marca = models.CharField(max_length=64)   # SHA-256 del `pin_hash` con que se activó: otra clave, no vale
    creada = models.DateTimeField()
    ultimo_uso = models.DateTimeField(null=True, blank=True)


class DesafioHuella(models.Model):
    """Un desafío para activar o para entrar: dura 5 minutos y sirve una vez. Al entrar no tiene correo."""
    REGISTRO, INGRESO = "registro", "ingreso"

    flujo_sha = models.CharField(max_length=64, unique=True)
    tipo = models.CharField(max_length=8)
    correo = models.CharField(max_length=254, blank=True, default="")
    desafio = models.CharField(max_length=64)
    clave_marca = models.CharField(max_length=64, blank=True, default="")
    vence = models.DateTimeField(db_index=True)
    usado_en = models.DateTimeField(null=True, blank=True)


class PcRespaldo(models.Model):
    """El permiso de un PC que guarda las hojas APK sin sesión (`movil/pc_respaldo.py`, MOVIL_PC_RESPALDO). Solo la huella del
    token. Quitarlo deja la fila, con su fecha."""
    huella = models.CharField(max_length=64, unique=True)
    nombre = models.CharField(max_length=40)
    dado_por = models.CharField(max_length=254)
    creado = models.DateTimeField()
    ultimo_uso = models.DateTimeField()
    quitado_en = models.DateTimeField(null=True, blank=True)
    # Lo ya anotado hoy en la auditoría, para no repetirlo: "2026-12-17 u:10.0.0.1 r:10.0.0.2" (u: se usó; r: rechazado).
    rastro = models.CharField(max_length=600, blank=True, default="")
