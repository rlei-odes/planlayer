"""The ID token's signature (planlayer.login.jws): each accepted algorithm against a key of its
kind, and the tokens that must be refused."""

import base64
import hashlib
import hmac
import json
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from planlayer.login import jws

CLAIMS = {"iss": "https://id.example.com", "sub": "u-1"}


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _part(d: dict[str, Any]) -> str:
    return b64(json.dumps(d).encode())


def _uint(n: int, size: int | None = None) -> str:
    return b64(n.to_bytes(size or (n.bit_length() + 7) // 8, "big"))


def rsa_jwk(key: rsa.RSAPublicKey, **extra: str) -> dict[str, Any]:
    n = key.public_numbers()
    return {"kty": "RSA", "n": _uint(n.n), "e": _uint(n.e), **extra}


def sign_rs256(key: rsa.RSAPrivateKey, header: dict[str, Any], claims: dict[str, Any]) -> str:
    signing_input = f"{_part(header)}.{_part(claims)}"
    sig = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{b64(sig)}"


RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _ec_token(alg: str, curve: ec.EllipticCurve, size: int) -> tuple[str, dict[str, Any]]:
    key = ec.generate_private_key(curve)
    digest = {"ES256": hashes.SHA256(), "ES384": hashes.SHA384(), "ES512": hashes.SHA512()}[alg]
    signing_input = f"{_part({'alg': alg})}.{_part(CLAIMS)}"
    r, s = decode_dss_signature(key.sign(signing_input.encode(), ec.ECDSA(digest)))
    n = key.public_key().public_numbers()
    crv = {"ES256": "P-256", "ES384": "P-384", "ES512": "P-521"}[alg]
    jwk = {"kty": "EC", "crv": crv, "x": _uint(n.x, size), "y": _uint(n.y, size)}
    sig = r.to_bytes(size, "big") + s.to_bytes(size, "big")
    return f"{signing_input}.{b64(sig)}", jwk


def _rsa_token(alg: str) -> tuple[str, dict[str, Any]]:
    digest = {"256": hashes.SHA256(), "384": hashes.SHA384(), "512": hashes.SHA512()}[alg[2:]]
    pad: padding.AsymmetricPadding = (
        padding.PKCS1v15()
        if alg.startswith("RS")
        else padding.PSS(mgf=padding.MGF1(digest), salt_length=digest.digest_size)
    )
    signing_input = f"{_part({'alg': alg, 'kid': 'k1'})}.{_part(CLAIMS)}"
    sig = RSA_KEY.sign(signing_input.encode(), pad, digest)
    return f"{signing_input}.{b64(sig)}", rsa_jwk(RSA_KEY.public_key(), kid="k1")


def _ed_token() -> tuple[str, dict[str, Any]]:
    key = Ed25519PrivateKey.generate()
    signing_input = f"{_part({'alg': 'EdDSA'})}.{_part(CLAIMS)}"
    raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    jwk = {"kty": "OKP", "crv": "Ed25519", "x": b64(raw)}
    return f"{signing_input}.{b64(key.sign(signing_input.encode()))}", jwk


@pytest.mark.parametrize(
    "token_and_key",
    [
        *(_rsa_token(a) for a in ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512")),
        _ec_token("ES256", ec.SECP256R1(), 32),
        _ec_token("ES384", ec.SECP384R1(), 48),
        _ec_token("ES512", ec.SECP521R1(), 66),
        _ed_token(),
    ],
    ids=lambda t: json.loads(base64.urlsafe_b64decode(t[0].split(".")[0] + "=="))["alg"],
)
def test_each_algorithm_verifies(token_and_key: tuple[str, dict[str, Any]]) -> None:
    token, jwk = token_and_key
    assert jws.verify(token, {"keys": [jwk]}) == CLAIMS
    # One bit of the signature changed fails.
    signing_input, sig = token.rsplit(".", 1)
    raw = bytearray(base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4)))
    raw[-1] ^= 1
    with pytest.raises(jws.InvalidToken, match="doesn't match"):
        jws.verify(f"{signing_input}.{b64(bytes(raw))}", {"keys": [jwk]})


def test_the_key_is_picked_by_its_id() -> None:
    token = sign_rs256(RSA_KEY, {"alg": "RS256", "kid": "new"}, CLAIMS)
    keys = [
        rsa_jwk(OTHER_RSA_KEY.public_key(), kid="old"),
        rsa_jwk(RSA_KEY.public_key(), kid="new"),
    ]
    assert jws.verify(token, {"keys": keys}) == CLAIMS
    # Rotated away: the provider no longer publishes the token's key.
    with pytest.raises(jws.InvalidToken, match="'new'"):
        jws.verify(token, {"keys": keys[:1]})


def test_without_a_key_id_each_matching_key_is_tried() -> None:
    token = sign_rs256(RSA_KEY, {"alg": "RS256"}, CLAIMS)
    keys = [rsa_jwk(OTHER_RSA_KEY.public_key()), rsa_jwk(RSA_KEY.public_key())]
    assert jws.verify(token, {"keys": keys}) == CLAIMS


def test_keys_for_encryption_or_another_algorithm_are_not_used() -> None:
    token = sign_rs256(RSA_KEY, {"alg": "RS256"}, CLAIMS)
    for extra in ({"use": "enc"}, {"alg": "PS256"}):
        with pytest.raises(jws.InvalidToken, match="none of the provider's keys"):
            jws.verify(token, {"keys": [rsa_jwk(RSA_KEY.public_key(), **extra)]})


def test_a_changed_payload_is_refused() -> None:
    header, _, sig = sign_rs256(RSA_KEY, {"alg": "RS256"}, CLAIMS).split(".")
    forged = f"{header}.{_part(CLAIMS | {'sub': 'admin'})}.{sig}"
    with pytest.raises(jws.InvalidToken, match="doesn't match"):
        jws.verify(forged, {"keys": [rsa_jwk(RSA_KEY.public_key())]})


def test_unsigned_and_hmac_tokens_are_refused() -> None:
    keys = {"keys": [rsa_jwk(RSA_KEY.public_key())]}
    unsigned = f"{_part({'alg': 'none'})}.{_part(CLAIMS)}."
    with pytest.raises(jws.InvalidToken, match="'none'"):
        jws.verify(unsigned, keys)
    # HS256 keyed with the RSA key's public modulus: the classic confusion of key kinds.
    signing_input = f"{_part({'alg': 'HS256'})}.{_part(CLAIMS)}"
    secret = keys["keys"][0]["n"].encode()
    mac = hmac.new(secret, signing_input.encode(), hashlib.sha256).digest()
    with pytest.raises(jws.InvalidToken, match="'HS256'"):
        jws.verify(f"{signing_input}.{b64(mac)}", keys)


def test_critical_header_extensions_are_refused() -> None:
    token = sign_rs256(RSA_KEY, {"alg": "RS256", "crit": ["exp"], "exp": 1}, CLAIMS)
    with pytest.raises(jws.InvalidToken, match="critical"):
        jws.verify(token, {"keys": [rsa_jwk(RSA_KEY.public_key())]})


def test_small_rsa_keys_are_refused() -> None:
    small = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    token = sign_rs256(small, {"alg": "RS256"}, CLAIMS)
    with pytest.raises(jws.InvalidToken, match="1024 bits"):
        jws.verify(token, {"keys": [rsa_jwk(small.public_key())]})


def test_an_ec_key_off_its_curve_is_refused() -> None:
    token, jwk = _ec_token("ES256", ec.SECP256R1(), 32)
    with pytest.raises(jws.InvalidToken, match="curve"):
        jws.verify(token, {"keys": [jwk | {"y": _uint(1, 32)}]})


@pytest.mark.parametrize(
    "token",
    ["", "a.b", "a.b.c.d", "!!.e30.", f"{_part({'alg': 'RS256'})}.WzFd.", "W10.e30.sig"],
)
def test_malformed_tokens_are_refused(token: str) -> None:
    with pytest.raises(jws.InvalidToken):
        jws.verify(token, {"keys": []})
