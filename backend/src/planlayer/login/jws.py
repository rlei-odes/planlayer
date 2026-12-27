"""The signature of an OpenID Connect ID token (a JWS in compact form, RFC 7515), checked against
the provider's published keys (a JWK set, RFC 7517).

The algorithms are the asymmetric ones providers sign ID tokens with: RSA (RS256/384/512,
PS256/384/512), ECDSA (ES256/384/512) and EdDSA with Ed25519. ``none`` and the HMAC algorithms
are refused: an HMAC token is signed with the client secret, which a public client doesn't have,
and accepting one would let whoever knows the secret sign tokens.
"""

import base64
import binascii
import json
from collections.abc import Callable
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from planlayer.texts import tr

MIN_RSA_BITS = 2048

_HASHES: dict[str, Callable[[], hashes.HashAlgorithm]] = {
    "256": hashes.SHA256,
    "384": hashes.SHA384,
    "512": hashes.SHA512,
}
_CURVES: dict[str, tuple[str, ec.EllipticCurve, int]] = {
    # alg: the JWK's crv, the curve, the length of r and of s in the signature
    "ES256": ("P-256", ec.SECP256R1(), 32),
    "ES384": ("P-384", ec.SECP384R1(), 48),
    "ES512": ("P-521", ec.SECP521R1(), 66),
}


class InvalidToken(Exception):
    """The token isn't signed by one of the keys; the message says why."""


def _b64(text: str) -> bytes:
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as e:
        raise InvalidToken(tr("not base64url")) from e


def _int(jwk: dict[str, Any], name: str) -> int:
    value = jwk.get(name)
    if not isinstance(value, str):
        raise InvalidToken(tr("a key has no {name}", name=name))
    return int.from_bytes(_b64(value), "big")


def _kty(alg: str) -> str:
    match alg[:2]:
        case "RS" | "PS":
            return "RSA"
        case "ES":
            return "EC"
        case _:
            return "OKP"


def _verifier(alg: str, jwk: dict[str, Any]) -> Callable[[bytes, bytes], None]:
    """A function checking a signature over a message with this key, raising InvalidSignature."""
    if alg[:2] in ("RS", "PS"):
        rsa_key = rsa.RSAPublicNumbers(_int(jwk, "e"), _int(jwk, "n")).public_key()
        if rsa_key.key_size < MIN_RSA_BITS:
            raise InvalidToken(
                tr("the provider's RSA key has {key_size} bits", key_size=rsa_key.key_size)
            )
        digest = _HASHES[alg[2:]]
        pad: padding.AsymmetricPadding = (
            padding.PKCS1v15()
            if alg[:2] == "RS"
            else padding.PSS(mgf=padding.MGF1(digest()), salt_length=digest().digest_size)
        )
        return lambda sig, msg: rsa_key.verify(sig, msg, pad, digest())
    if alg in _CURVES:
        crv, curve, size = _CURVES[alg]
        if jwk.get("crv") != crv:
            raise InvalidToken(tr("{alg} needs a {crv} key", alg=alg, crv=crv))
        try:
            point = ec.EllipticCurvePublicNumbers(_int(jwk, "x"), _int(jwk, "y"), curve)
            ec_key = point.public_key()
        except ValueError as e:
            raise InvalidToken(tr("a key is not a point on its curve")) from e

        def check_ec(sig: bytes, msg: bytes) -> None:
            if len(sig) != 2 * size:
                raise InvalidSignature
            r, s = int.from_bytes(sig[:size], "big"), int.from_bytes(sig[size:], "big")
            ec_key.verify(encode_dss_signature(r, s), msg, ec.ECDSA(_HASHES[alg[2:]]()))

        return check_ec
    # EdDSA
    x = jwk.get("x")
    if jwk.get("crv") != "Ed25519" or not isinstance(x, str):
        raise InvalidToken(tr("EdDSA needs an Ed25519 key"))
    try:
        ed_key = Ed25519PublicKey.from_public_bytes(_b64(x))
    except ValueError as e:
        raise InvalidToken(tr("an Ed25519 key is not 32 bytes")) from e
    return lambda sig, msg: ed_key.verify(sig, msg)


ALGORITHMS = frozenset(
    [f"{p}{n}" for p in ("RS", "PS") for n in _HASHES] + list(_CURVES) + ["EdDSA"]
)


def verify(token: str, jwks: dict[str, Any]) -> dict[str, Any]:
    """The token's claims, once its signature is found to be by one of the keys in ``jwks``."""
    parts = token.split(".")
    if len(parts) != 3:
        raise InvalidToken(tr("not a signed JWT"))
    try:
        header = json.loads(_b64(parts[0]))
        claims = json.loads(_b64(parts[1]))
    except ValueError as e:
        raise InvalidToken(tr("not a signed JWT")) from e
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise InvalidToken(tr("not a signed JWT"))
    alg = header.get("alg")
    if alg not in ALGORITHMS:
        raise InvalidToken(tr("signed with {alg}, which isn't accepted", alg=repr(alg)))
    if "crit" in header:
        raise InvalidToken(tr("the header has critical extensions"))
    kid = header.get("kid")
    keys = jwks.get("keys")
    candidates = [
        k
        for k in (keys if isinstance(keys, list) else [])
        if isinstance(k, dict)
        and k.get("kty") == _kty(alg)
        and k.get("use", "sig") == "sig"
        and k.get("alg", alg) == alg
        and (kid is None or k.get("kid") == kid)
    ]
    if not candidates:
        raise InvalidToken(
            tr(
                "none of the provider's keys is a {alg} key with the id {kid}",
                alg=alg,
                kid=repr(kid),
            )
        )
    message, signature = f"{parts[0]}.{parts[1]}".encode(), _b64(parts[2])
    for jwk in candidates:
        try:
            _verifier(alg, jwk)(signature, message)
            return claims
        except InvalidSignature:
            continue
    raise InvalidToken(tr("the signature doesn't match the provider's key"))
