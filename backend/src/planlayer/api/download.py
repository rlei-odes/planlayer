"""The header of a file download."""

import re
import urllib.parse

_PLAIN = re.compile(r"[A-Za-z0-9._-]+")


def attachment(filename: str) -> dict[str, str]:
    """``Content-Disposition`` for ``filename``, which may hold a code with any character: a
    plain name as it is; any other with an ASCII fallback and the name encoded (RFC 6266)."""
    if _PLAIN.fullmatch(filename):
        return {"Content-Disposition": f'attachment; filename="{filename}"'}
    fallback = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    encoded = urllib.parse.quote(filename, safe="")
    value = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"
    return {"Content-Disposition": value}
