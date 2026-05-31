"""Cryptographic helpers for Minecraft online-mode sessions."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def minecraft_server_hash(server_id: str, shared_secret: bytes, public_key_der: bytes) -> str:
    """Return the signed two's-complement SHA-1 hash used by Mojang session join."""

    digest = hashlib.sha1(server_id.encode("iso-8859-1") + shared_secret + public_key_der).digest()
    value = int.from_bytes(digest, "big", signed=True)
    return format(value, "x")


@dataclass(frozen=True, slots=True)
class RsaKeyPair:
    private_key: rsa.RSAPrivateKey

    @classmethod
    def generate(cls, *, key_size: int = 1024) -> RsaKeyPair:
        return cls(
            rsa.generate_private_key(
                public_exponent=65537,
                key_size=key_size,
            )
        )

    @property
    def public_key_der(self) -> bytes:
        return self.private_key.public_key().public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )

    def decrypt_pkcs1v15(self, data: bytes) -> bytes:
        return self.private_key.decrypt(data, padding.PKCS1v15())

    def encrypt_with_public_key(self, data: bytes) -> bytes:
        return self.private_key.public_key().encrypt(data, padding.PKCS1v15())


def load_public_key_der(public_key_der: bytes):
    return serialization.load_der_public_key(public_key_der)


def encrypt_with_public_key_der(public_key_der: bytes, data: bytes) -> bytes:
    return load_public_key_der(public_key_der).encrypt(data, padding.PKCS1v15())


def generate_shared_secret(length: int = 16) -> bytes:
    return os.urandom(length)


@dataclass(slots=True)
class AesCfb8Stream:
    """Minecraft's AES/CFB8 stream cipher wrapper."""

    shared_secret: bytes
    _encryptor: object = None
    _decryptor: object = None

    def __post_init__(self) -> None:
        cipher = Cipher(algorithms.AES(self.shared_secret), modes.CFB8(self.shared_secret))
        self._encryptor = cipher.encryptor()
        self._decryptor = cipher.decryptor()

    def encrypt(self, data: bytes) -> bytes:
        return self._encryptor.update(data)

    def decrypt(self, data: bytes) -> bytes:
        return self._decryptor.update(data)


def sha1_digest(*parts: bytes) -> bytes:
    digest = hashes.Hash(hashes.SHA1())
    for part in parts:
        digest.update(part)
    return digest.finalize()
