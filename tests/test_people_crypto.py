"""Authenticator codes and passkeys, checked with a software authenticator (no browser or phone needed)."""

import base64
import hashlib
import json
import struct

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from app.people import cbor, totp
from app.people import webauthn as wa

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()  # the RFC 6238 test key


def test_totp_matches_the_rfc_test_vector():
    assert totp.code_at(RFC_SECRET, 1) == "287082"  # RFC 6238, T=59 s, last six digits
    assert totp.verify(RFC_SECRET, "287082", now=59) == 1


def test_totp_allows_one_step_of_drift_and_refuses_replay():
    c = totp.code_at(RFC_SECRET, 10)
    assert totp.verify(RFC_SECRET, c, now=10 * 30 + 31) == 10  # one step late
    assert totp.verify(RFC_SECRET, c, now=10 * 30 + 95) is None  # too late
    assert totp.verify(RFC_SECRET, c, last_counter=10, now=10 * 30) is None  # already used
    assert totp.verify(RFC_SECRET, "12345", now=0) is None and totp.verify(RFC_SECRET, "abcdef", now=0) is None


def test_totp_uri_and_new_secret():
    s = totp.new_secret()
    assert len(totp._key(s)) == 20
    u = totp.otpauth_uri(s, "alice@example.test")
    assert u.startswith("otpauth://totp/World%20Assistant%3Aalice%40example.test?secret=" + s)


def _cbor(v):
    if v is None:
        return b"\xf6"
    if isinstance(v, bool):
        return b"\xf5" if v else b"\xf4"
    if isinstance(v, int):
        return _hd(0, v) if v >= 0 else _hd(1, -1 - v)
    if isinstance(v, bytes):
        return _hd(2, len(v)) + v
    if isinstance(v, str):
        b = v.encode()
        return _hd(3, len(b)) + b
    if isinstance(v, list):
        return _hd(4, len(v)) + b"".join(_cbor(x) for x in v)
    return _hd(5, len(v)) + b"".join(_cbor(k) + _cbor(x) for k, x in v.items())


def _hd(major, n):
    if n < 24:
        return bytes([major << 5 | n])
    if n < 256:
        return bytes([major << 5 | 24, n])
    if n < 65536:
        return bytes([major << 5 | 25]) + n.to_bytes(2, "big")
    return bytes([major << 5 | 26]) + n.to_bytes(4, "big")


def test_cbor_round_trip_and_refusals():
    v = {"fmt": "none", 1: [1, -7, b"ab", True, None], -3: 70000}
    assert cbor.loads(_cbor(v)) == v
    with pytest.raises(cbor.CborError):
        cbor.loads(b"\xa1\x01")  # a map promising a pair it does not have
    with pytest.raises(cbor.CborError):
        cbor.loads(b"\xf9\x00\x00")  # a float: not accepted


RP, ORIGIN = "wa.example.ts.net", "https://wa.example.ts.net"


class Authenticator:
    """A passkey in software: a P-256 key, made and used the way a browser would hand it over."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred = b"cred-id-0123456789"
        self.count = 0

    def _cose(self):
        n = self.key.public_key().public_numbers()
        return {1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}

    def register(self, challenge, *, rp=RP, origin=ORIGIN, flags=0x45):
        ad = hashlib.sha256(rp.encode()).digest() + bytes([flags]) + struct.pack(">I", 0) + b"\0" * 16
        ad += len(self.cred).to_bytes(2, "big") + self.cred + _cbor(self._cose())
        cd = json.dumps({"type": "webauthn.create", "challenge": challenge, "origin": origin}).encode()
        return {"client_data_json": wa.b64u(cd), "attestation_object": wa.b64u(_cbor({"fmt": "none", "attStmt": {}, "authData": ad}))}

    def sign_in(self, challenge, *, rp=RP, origin=ORIGIN, flags=0x05, bump=1, kind="webauthn.get"):
        self.count += bump
        ad = hashlib.sha256(rp.encode()).digest() + bytes([flags]) + struct.pack(">I", self.count)
        cd = json.dumps({"type": kind, "challenge": challenge, "origin": origin}).encode()
        sig = self.key.sign(ad + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {"client_data_json": wa.b64u(cd), "authenticator_data": wa.b64u(ad), "signature": wa.b64u(sig)}


def _register(a, ch="c1"):
    r = a.register(ch)
    return wa.verify_registration(challenge=ch, rp_id=RP, origin=ORIGIN, **r)


def test_passkey_registration_and_sign_in():
    a = Authenticator()
    reg = _register(a)
    assert reg["credential_id"] == wa.b64u(a.cred)
    new = wa.verify_assertion(challenge="c2", rp_id=RP, origin=ORIGIN, public_key_pem=reg["public_key"], sign_count=0, **a.sign_in("c2"))
    assert new == 1
    again = a.sign_in("c3")
    assert wa.verify_assertion(challenge="c3", rp_id=RP, origin=ORIGIN, public_key_pem=reg["public_key"], sign_count=1, **again) == 2


@pytest.mark.parametrize(
    "tweak,why",
    [
        ({"challenge": "other"}, "challenge"),
        ({"origin": "https://evil.example"}, "different address"),
        ({"rp": "evil.example"}, "different site"),
        ({"flags": 0x01}, "unlock"),  # present but not verified
        ({"flags": 0x04}, "present"),  # verified but not present
        ({"kind": "webauthn.create"}, "kind"),
    ],
)
def test_passkey_sign_in_refuses_the_wrong_thing(tweak, why):
    a = Authenticator()
    reg = _register(a)
    kw = {k: v for k, v in tweak.items() if k != "challenge"}
    resp = a.sign_in("c2", **kw)
    ch = tweak.get("challenge", "c2")
    with pytest.raises(wa.WebAuthnError):
        wa.verify_assertion(challenge=ch, rp_id=RP, origin=ORIGIN, public_key_pem=reg["public_key"], sign_count=0, **resp)


def test_passkey_refuses_a_forged_signature_and_a_copied_key():
    a, other = Authenticator(), Authenticator()
    reg = _register(a)
    forged = other.sign_in("c2")
    with pytest.raises(wa.WebAuthnError, match="signature"):
        wa.verify_assertion(challenge="c2", rp_id=RP, origin=ORIGIN, public_key_pem=reg["public_key"], sign_count=0, **forged)
    good = a.sign_in("c3")
    with pytest.raises(wa.WebAuthnError, match="counter"):
        wa.verify_assertion(challenge="c3", rp_id=RP, origin=ORIGIN, public_key_pem=reg["public_key"], sign_count=5, **good)


def test_passkey_registration_refusals():
    a = Authenticator()
    with pytest.raises(wa.WebAuthnError):
        wa.verify_registration(challenge="c1", rp_id=RP, origin=ORIGIN, **a.register("nope"))
    with pytest.raises(wa.WebAuthnError):
        wa.verify_registration(challenge="c1", rp_id=RP, origin=ORIGIN, **a.register("c1", flags=0x41))  # no unlock


def test_relying_party_needs_https():
    assert wa.rp_for("wa.example.ts.net", True) == ("wa.example.ts.net", "https://wa.example.ts.net")
    assert wa.rp_for("localhost:8000", False) == ("localhost", "http://localhost:8000")
    with pytest.raises(wa.WebAuthnError):
        wa.rp_for("192.168.1.10:8000", False)
