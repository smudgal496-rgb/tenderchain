"""Cryptography helpers.

Three ideas are used in this project:

1. HASHING    - a fingerprint of data. Change one letter and the hash changes completely.
2. SIGNATURES - a private key signs, the matching public key verifies who signed.
3. SEALED BID - a bid is encrypted with the bidder's password, and only its hash
                (the "commitment") is made public until the bids are opened.
"""
import base64
import hashlib
import json
import os

from cryptography.exceptions import InvalidSignature
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


class WrongPassword(Exception):
    """The password could not unlock the private key or the sealed bid."""


# ---------- 1. Hashing ----------

def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def to_json(data):
    """Turn data into text the same way every time, so its hash is repeatable."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def hash_data(data):
    return sha256(to_json(data))


# ---------- 2. Digital signatures (ECDSA, the same family Bitcoin uses) ----------

def create_key_pair(password):
    """Return (private_key, public_key) as text. The private key is locked with the password."""
    private_key = ec.generate_private_key(ec.SECP256K1())
    locked_private = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(password.encode()),
    )
    public = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return locked_private.decode(), public.decode()


def sign(message, locked_private_key, password):
    try:
        key = serialization.load_pem_private_key(locked_private_key.encode(), password.encode())
    except (ValueError, TypeError) as error:
        raise WrongPassword("Wrong password: the action was not signed.") from error
    return key.sign(message.encode("utf-8"), ec.ECDSA(hashes.SHA256())).hex()


def is_signature_valid(message, signature, public_key):
    try:
        key = serialization.load_pem_public_key(public_key.encode())
        key.verify(bytes.fromhex(signature), message.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError):
        return False


# ---------- 3. Sealed bids ----------

def make_commitment(amount, days, proposal_hash, salt):
    """The public fingerprint of a secret bid.

    The random salt matters: without it, someone could hash every likely price
    and see which one matches.
    """
    return hash_data({"amount": amount, "days": days, "proposal_hash": proposal_hash, "salt": salt})


def _key_from_password(password, salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=200_000)
    return base64.urlsafe_b64encode(kdf.derive(password.encode()))


def encrypt(text, password):
    salt = os.urandom(16)
    token = Fernet(_key_from_password(password, salt)).encrypt(text.encode("utf-8"))
    return salt.hex() + ":" + token.decode()


def decrypt(sealed, password):
    salt, token = sealed.split(":", 1)
    try:
        return Fernet(_key_from_password(password, bytes.fromhex(salt))).decrypt(token.encode()).decode("utf-8")
    except InvalidToken as error:
        raise WrongPassword("Wrong password: the sealed bid could not be opened.") from error
