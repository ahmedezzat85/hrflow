"""File storage (BASE-5): where uploaded files live, what is accepted, and when they may be downloaded.

- `LocalFolderStore` keeps files in one folder under generated names. A user's file name is never used as a path.
  Other places (a cloud bucket) can come later behind the same four methods.
- `check_upload` refuses files that are too big or whose content is not an allowed type. The type is read from the
  first bytes, never from the name or the browser's claim. Medical images (DICOM), programs and scripts are always
  refused, including web pages and other markup, which a browser could run.
- Every new file starts `pending`. A `Scanner` marks it `clean` or `infected`, and only a clean file can be
  downloaded. `FakeScanner` is for tests; a ClamAV scanner comes with the deployment.
"""
import hashlib
import io
import os
import re
import uuid
import zipfile
from dataclasses import dataclass
from typing import Protocol

PENDING, CLEAN, INFECTED = "pending", "clean", "infected"
SCAN_STATES = (PENDING, CLEAN, INFECTED)

DEFAULT_MAX_BYTES = 20 * 1024 * 1024

# Content types this platform accepts by default. Each module may allow fewer.
PDF, PNG, JPEG, DOCX, XLSX, TEXT = (
    "application/pdf", "image/png", "image/jpeg",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain",
)
DEFAULT_ALLOWED = frozenset({PDF, PNG, JPEG, DOCX, XLSX, TEXT})


class UploadRefused(ValueError):
    """The file is not accepted. `reason` is safe to show the person who uploaded it."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def is_dicom(data: bytes) -> bool:
    return len(data) >= 132 and data[128:132] == b"DICM"


def _is_program(data: bytes) -> bool:
    return data[:2] == b"MZ" or data[:4] == b"\x7fELF" or data[:4] in (
        b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe",
    ) or data[:2] == b"#!" or data[:64].removeprefix(b"\xef\xbb\xbf").lstrip().lower().startswith(b"@echo off")


# Text that a browser or server would run rather than show: web pages, SVG, XML, PHP and embedded scripts.
_MARKUP_START = re.compile(rb"^(?:\xef\xbb\xbf)?\s*<\s*[!?a-zA-Z]")
_ACTIVE_CONTENT = re.compile(
    rb"(?i)<\s*(?:script|html|svg|iframe|object|embed|body|meta|link|style|form|img|xml)\b|<\?|\bjavascript\s*:")


def _is_markup_or_script(data: bytes) -> bool:
    sample = data[:65536]
    return bool(_MARKUP_START.match(sample) or _ACTIVE_CONTENT.search(sample))


def _office_type(data: bytes) -> str | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
    except (zipfile.BadZipFile, ValueError):
        return None
    if "[Content_Types].xml" not in names or any(n.lower().endswith("vbaproject.bin") for n in names):
        return None  # not an Office file, or one that carries macros
    if any(n.startswith("word/") for n in names):
        return DOCX
    if any(n.startswith("xl/") for n in names):
        return XLSX
    return None


def _looks_like_text(data: bytes) -> bool:
    if b"\x00" in data[:8192]:
        return False
    try:
        data[:65536].decode("utf-8")
    except UnicodeDecodeError as exc:
        return exc.start > 65530  # cut in the middle of a character at the sample's end
    return True


def detect_type(data: bytes) -> str | None:
    """The real type from the content, or None if it is not one this platform knows."""
    if is_dicom(data) or _is_program(data):
        return None
    if data[:5] == b"%PDF-":
        return PDF
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return PNG
    if data[:3] == b"\xff\xd8\xff":
        return JPEG
    if data[:4] == b"PK\x03\x04":
        return _office_type(data)
    if data and _looks_like_text(data) and not _is_markup_or_script(data):
        return TEXT
    return None


@dataclass(frozen=True)
class CheckedFile:
    content_type: str
    size: int
    sha256: str


def check_upload(data: bytes, *, max_bytes: int = DEFAULT_MAX_BYTES,
                 allowed: frozenset[str] = DEFAULT_ALLOWED) -> CheckedFile:
    if not data:
        raise UploadRefused("the file is empty")
    if len(data) > max_bytes:
        raise UploadRefused(f"the file is larger than {max_bytes // (1024 * 1024)} MB")
    if is_dicom(data):
        raise UploadRefused("medical images (DICOM) cannot be stored here")
    if _is_program(data):
        raise UploadRefused("programs and scripts cannot be stored here")
    if data[:5] != b"%PDF-" and _looks_like_text(data) and _is_markup_or_script(data):
        raise UploadRefused("web pages and scripts cannot be stored here")
    kind = detect_type(data)
    if kind is None or kind not in allowed:
        raise UploadRefused("this type of file is not accepted here")
    return CheckedFile(content_type=kind, size=len(data), sha256=hashlib.sha256(data).hexdigest())


def safe_display_name(name: str, limit: int = 200) -> str:
    """The name shown to people and used in downloads: no folders, no control characters."""
    name = os.path.basename((name or "").replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip().strip(".")
    return (name or "file")[:limit]


class FileStore(Protocol):
    def put(self, data: bytes) -> str: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def list(self) -> list[str]: ...
    def modified_at(self, key: str) -> float: ...


_KEY = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{32}$")


class LocalFolderStore:
    """Files under `root`, named by a random key such as `ab/ab12...`. Keys from outside are checked, so a stored
    key can never point outside the folder."""

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)

    def _path(self, key: str) -> str:
        if not _KEY.match(key or ""):
            raise KeyError("not a storage key")
        return os.path.join(self.root, *key.split("/"))

    def put(self, data: bytes) -> str:
        name = uuid.uuid4().hex
        key = f"{name[:2]}/{name}"
        path = self._path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.part"
        with open(tmp, "xb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return key

    def get(self, key: str) -> bytes:
        with open(self._path(key), "rb") as fh:
            return fh.read()

    def delete(self, key: str) -> None:
        try:
            os.remove(self._path(key))
        except FileNotFoundError:
            pass

    def modified_at(self, key: str) -> float:
        return os.path.getmtime(self._path(key))

    def list(self) -> list[str]:
        keys = []
        for sub in sorted(os.listdir(self.root)):
            folder = os.path.join(self.root, sub)
            if os.path.isdir(folder):
                keys += [f"{sub}/{n}" for n in sorted(os.listdir(folder)) if _KEY.match(f"{sub}/{n}")]
        return keys


class Scanner(Protocol):
    def scan(self, data: bytes) -> str: ...  # CLEAN or INFECTED; raise if the scanner is unavailable


# The standard antivirus test string, kept in two parts so this source file is not itself flagged.
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + b"EICAR-STANDARD-" + b"ANTIVIRUS-TEST-FILE!$H+H*"


class FakeScanner:
    """For tests: finds only the standard EICAR test string, like a real scanner would."""

    def __init__(self, available: bool = True):
        self.available = available
        self.scanned = 0

    def scan(self, data: bytes) -> str:
        if not self.available:
            raise ConnectionError("scanner unavailable")
        self.scanned += 1
        return INFECTED if EICAR in data else CLEAN
