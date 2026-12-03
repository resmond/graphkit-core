"""Native files kept as materials (no Qt): FreeCAD documents, as captured, byte for byte.

Materials are text, with one exception: a project's own native files, which test scripts and
the application itself open (decided 2026-12-02). A FreeCAD document (``.FCStd``, and its
backup ``.FCBak``) is a zip archive; the material keeps the archive unchanged, and a model reads
a text view of it made here: the archive's members, then ``Document.xml`` (the objects, their
properties and expressions). Nothing is extracted to disk and nothing in it is run.

PDF and images stay out of scope.
"""

from __future__ import annotations

import io
import zipfile

# extension -> what it is; a reader below makes its text view
NATIVE = {
    "fcstd": "FreeCAD document",
    "fcbak": "FreeCAD document (backup)",
}
MAX_BYTES = 50_000_000  # a native file larger than this is not kept
MAX_XML = 20_000_000  # Document.xml is read up to this size (a zip can expand a lot)
TEXT_MEMBERS = ("Document.xml", "GuiDocument.xml")


class NativeError(ValueError):
    pass


def is_native(fmt: str) -> bool:
    return fmt.lower().lstrip(".") in NATIVE


def check_native(data: bytes, fmt: str, where: str = "") -> bytes:
    """``data`` is a file of the native format ``fmt``, or NativeError says why not."""
    fmt = fmt.lower().lstrip(".")
    if len(data) > MAX_BYTES:
        raise NativeError(f"{where}: larger than {MAX_BYTES:,} bytes")
    if fmt in ("fcstd", "fcbak"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "Document.xml" not in z.namelist():
                    raise NativeError(f"{where}: a zip without Document.xml, not a FreeCAD file")
        except zipfile.BadZipFile:
            raise NativeError(f"{where}: not a FreeCAD document (not a zip archive)") from None
        return data
    raise NativeError(f"{where}: {fmt} is not a native format")


def text_view(data: bytes, fmt: str) -> str:
    """What a model (or the preview) reads in place of the native file's bytes."""
    fmt = fmt.lower().lstrip(".")
    kind = NATIVE.get(fmt, fmt)
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return f"# {kind}: the archive cannot be read\n"
    with z:
        infos = z.infolist()
        out = [f"# {kind}: {len(infos)} members (a text view; the file is kept as captured)", ""]
        out += [f"- {i.filename}  ({i.file_size:,} bytes)" for i in infos]
        for name in TEXT_MEMBERS:
            info = next((i for i in infos if i.filename == name), None)
            if info is None:
                continue
            out += ["", f"## {name}", ""]
            if info.file_size > MAX_XML:
                out.append(f"(not shown: {info.file_size:,} bytes, over {MAX_XML:,})")
                continue
            with z.open(info) as f:
                raw = f.read(MAX_XML + 1)[:MAX_XML]
            out.append(raw.decode("utf-8", errors="replace"))
    return "\n".join(out) + "\n"
