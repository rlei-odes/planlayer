"""A TrueType font as Embedded OpenType (EOT, version 2.2, uncompressed, not obfuscated): the
form PowerPoint keeps an embedded font in (``ppt/fonts/*.fntdata``). The header repeats what the
font's own tables say: its names, weight, embedding permissions, Unicode and code page ranges and
checksum; the font follows it whole, so every glyph is there."""

import struct

VERSION = 0x00020002
MAGIC = 0x504C
ROOT_CHECKSUM = 0x50475342  # the checksum of an empty root string
DEFAULT_CHARSET = 1


def _tables(ttf: bytes) -> dict[str, bytes]:
    count = struct.unpack_from(">H", ttf, 4)[0]
    out = {}
    for i in range(count):
        tag, _, offset, length = struct.unpack_from(">4sIII", ttf, 12 + 16 * i)
        out[tag.decode("latin-1")] = ttf[offset : offset + length]
    return out


def _names(name: bytes) -> dict[int, str]:
    """The font's names in Windows Unicode English, by name id."""
    count, strings = struct.unpack_from(">HH", name, 2)
    out = {}
    for i in range(count):
        platform, encoding, language, name_id, length, offset = struct.unpack_from(
            ">HHHHHH", name, 6 + 12 * i
        )
        if (platform, encoding, language) == (3, 1, 0x409):
            start = strings + offset
            out[name_id] = name[start : start + length].decode("utf-16-be")
    return out


def eot(ttf: bytes) -> bytes:
    t = _tables(ttf)
    os2, head = t["OS/2"], t["head"]
    weight = struct.unpack_from(">H", os2, 4)[0]
    fs_type = struct.unpack_from(">H", os2, 8)[0]
    panose = os2[32:42]
    unicode_ranges = struct.unpack_from(">IIII", os2, 42)
    italic = struct.unpack_from(">H", os2, 62)[0] & 1
    code_pages = struct.unpack_from(">II", os2, 78)
    checksum = struct.unpack_from(">I", head, 8)[0]
    names = _names(t["name"])
    header = bytearray(struct.pack("<IIII", 0, len(ttf), VERSION, 0))
    header += panose + bytes([DEFAULT_CHARSET, italic])
    header += struct.pack("<IHH", weight, fs_type, MAGIC)
    header += struct.pack("<IIII", *unicode_ranges) + struct.pack("<II", *code_pages)
    header += struct.pack("<I", checksum) + struct.pack("<IIII", 0, 0, 0, 0)
    for name_id in (1, 2, 5, 4):  # family, style, version, full name
        text = names.get(name_id, "").encode("utf-16-le")
        header += struct.pack("<HH", 0, len(text)) + text
    header += struct.pack("<HH", 0, 0)  # no root string
    header += struct.pack("<II", ROOT_CHECKSUM, 0)  # its checksum; no EUDC code page
    header += struct.pack("<HH", 0, 0)  # no signature
    header += struct.pack("<II", 0, 0)  # no EUDC font
    struct.pack_into("<I", header, 0, len(header) + len(ttf))
    return bytes(header) + ttf
