"""Just enough CBOR (RFC 8949) to read a passkey's attestation object and public key: unsigned and negative integers,
byte and text strings, arrays and maps, true, false and null. Anything else is refused."""

from __future__ import annotations

from typing import Any


class CborError(ValueError):
    pass


def loads(data: bytes) -> Any:
    v, i = _item(data, 0, 0)
    if i != len(data):
        raise CborError("trailing bytes")
    return v


def loads_prefix(data: bytes) -> tuple[Any, int]:
    """The first item, and how many bytes it took (a passkey's public key is followed by extension data)."""
    return _item(data, 0, 0)


def _head(b: bytes, i: int) -> tuple[int, int, int]:
    if i >= len(b):
        raise CborError("truncated")
    major, info = b[i] >> 5, b[i] & 0x1F
    i += 1
    if info < 24:
        return major, info, i
    size = {24: 1, 25: 2, 26: 4, 27: 8}.get(info)
    if size is None or i + size > len(b):
        raise CborError("unsupported or truncated length")
    return major, int.from_bytes(b[i : i + size], "big"), i + size


def _item(b: bytes, i: int, depth: int) -> tuple[Any, int]:
    if depth > 8:
        raise CborError("too deep")
    if i < len(b) and b[i] in (0xF4, 0xF5, 0xF6):
        return {0xF4: False, 0xF5: True, 0xF6: None}[b[i]], i + 1
    major, n, i = _head(b, i)
    if major == 0:
        return n, i
    if major == 1:
        return -1 - n, i
    if major in (2, 3):
        if i + n > len(b):
            raise CborError("truncated")
        raw = b[i : i + n]
        return (bytes(raw) if major == 2 else raw.decode("utf-8")), i + n
    if major == 4:
        out = []
        for _ in range(n):
            v, i = _item(b, i, depth + 1)
            out.append(v)
        return out, i
    if major == 5:
        d: dict[Any, Any] = {}
        for _ in range(n):
            k, i = _item(b, i, depth + 1)
            v, i = _item(b, i, depth + 1)
            d[k] = v
        return d, i
    raise CborError("unsupported type")
