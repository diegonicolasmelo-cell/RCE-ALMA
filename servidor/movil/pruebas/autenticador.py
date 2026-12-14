"""Un teléfono de mentira que firma de verdad: crea llaves ES256 y responde como `navigator.credentials` (JSON estándar de
WebAuthn). Nada se simula del lado del servidor. Todo inventado."""
import hashlib
import json
import secrets

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fido2 import cbor
from fido2.cose import ES256
from fido2.utils import websafe_encode

ORIGEN = "https://kaptus.inventado.test"
RP = "kaptus.inventado.test"
UP, UV, BE, BS, AT = 0x01, 0x04, 0x08, 0x10, 0x40


class Telefono:
    """`origen`, `rp`, `banderas` y `cruzado` se cambian para fingir un sitio falso o un teléfono que no verificó a nadie."""

    def __init__(self, origen=ORIGEN, rp=RP, banderas=UP | UV, contador=None, cruzado=False):
        self.origen, self.rp, self.banderas, self.cruzado = origen, rp, banderas, cruzado
        self.contador = contador   # None = siempre 0, como iCloud
        self.privada = ec.generate_private_key(ec.SECP256R1())
        self.id = secrets.token_bytes(32)
        self.usuario = None

    @property
    def credencial(self):
        return websafe_encode(self.id)

    def _cliente(self, tipo, desafio):
        return json.dumps({"type": tipo, "challenge": desafio, "origin": self.origen, "crossOrigin": self.cruzado}).encode()

    def _datos(self, extra=b"", banderas=0):
        if self.contador is not None:
            self.contador += 1
        return (hashlib.sha256(self.rp.encode()).digest() + bytes([self.banderas | banderas])
                + (self.contador or 0).to_bytes(4, "big") + extra)

    def crear(self, opciones):
        self.usuario = opciones["user"]["id"]
        publica = cbor.encode(ES256.from_cryptography_key(self.privada.public_key()))
        atestada = bytes(16) + len(self.id).to_bytes(2, "big") + self.id + publica
        objeto = cbor.encode({"fmt": "none", "attStmt": {}, "authData": self._datos(atestada, AT)})
        return self._respuesta({"clientDataJSON": websafe_encode(self._cliente("webauthn.create", opciones["challenge"])),
                                "attestationObject": websafe_encode(objeto), "transports": ["internal"]})

    def firmar(self, opciones, usuario=False):
        datos, cliente = self._datos(), self._cliente("webauthn.get", opciones["challenge"])
        firma = self.privada.sign(datos + hashlib.sha256(cliente).digest(), ec.ECDSA(hashes.SHA256()))
        return self._respuesta({"clientDataJSON": websafe_encode(cliente), "authenticatorData": websafe_encode(datos),
                                "signature": websafe_encode(firma), "userHandle": usuario or None})

    def _respuesta(self, response):
        return {"id": self.credencial, "rawId": self.credencial, "type": "public-key", "response": response,
                "authenticatorAttachment": "platform", "clientExtensionResults": {}}
