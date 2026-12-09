"""Offline privacy, asset and source validation. Never calls a model or deploys anything to Azure."""
from __future__ import annotations

import ast
import csv
import io
import json
import re
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOCKED_EXTENSIONS = {
    ".pem", ".key", ".crt", ".cer", ".der", ".pfx", ".p12", ".p7b", ".p7c", ".jks",
    ".keystore", ".ppk", ".asc", ".gpg", ".pgp", ".csr", ".kdbx",
}
TEXT_EXTENSIONS = {".py", ".json", ".jsonl", ".md", ".html", ".csv", ".txt", ".yml", ".yaml", ".ps1"}
TEXT_NAMES = {".gitignore", ".env.example", "license"}
PNG_CHUNKS = {b"IHDR", b"IDAT", b"IEND", b"PLTE", b"tRNS"}
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
EXPECTED_BINARIES = {
    "docs/images/hero.png", "docs/images/flow.gif", "docs/images/demo.gif", "docs/images/slider.gif",
    "docs/images/split.gif", "docs/images/swap.gif",
    "docs/microsoft-advantages.pdf", "docs/at-a-glance.pdf",
    "presentation/decision-model-poc-walkthrough.pptx",
}
PRIVATE_PATTERNS = [
    (re.compile(r"/subscriptions/[0-9a-f-]{36}/resourceGroups/", re.IGNORECASE), "Azure resource ID"),
    (re.compile(r"https://(?:[a-z0-9-]+\.)*vault\.azure\.net/secrets/[a-z0-9-]+/[0-9a-f]{32}", re.IGNORECASE), "Key Vault secret URI"),
    (re.compile(r"(?:api[_-]?key|access[_-]?token|client[_-]?secret)[\"']?[ \t]*[:=][ \t]*[\"']?[A-Za-z0-9+/=_-]{32,}", re.IGNORECASE),
     "credential value"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), "bearer token"),
    (re.compile(r"https?://[a-z0-9][a-z0-9-]*\.(?:services\.ai\.azure\.com|cognitiveservices\.azure\.com|openai\.azure\.com)",
                re.IGNORECASE), "real Azure AI endpoint name (use <your-foundry-resource>)"),
    (re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.(?:com|org|net)\b|users\.noreply\.github\.com\b)"
                r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"), "email address"),
]
GUID_PATTERN = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)


def repository_files() -> list[Path]:
    result = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                            cwd=ROOT, capture_output=True, text=True, check=True)
    return [ROOT / name for name in sorted(set(result.stdout.splitlines())) if (ROOT / name).is_file()]


def scan_text(text: str, guids: bool = True) -> None:
    for pattern, label in PRIVATE_PATTERNS:
        if pattern.search(text):
            raise ValueError(f"Potential private identifier or credential ({label}); use a generic placeholder.")
    if guids:
        for match in GUID_PATTERN.finditer(text):
            if match.group() != "00000000-0000-0000-0000-000000000000":
                raise ValueError("GUID found (tenant, subscription or object ID?); use 00000000-0000-0000-0000-000000000000.")


def validate_png(data: bytes) -> None:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG signature.")
    offset, seen, ended = 8, set(), False
    while offset < len(data):
        if offset + 12 > len(data):
            raise ValueError("Truncated PNG chunk.")
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(data):
            raise ValueError("Truncated PNG data.")
        if kind not in PNG_CHUNKS:
            raise ValueError(f"PNG metadata or unsupported chunk {kind!r}; strip metadata before publishing.")
        if zlib.crc32(data[offset + 4:end - 4]) & 0xFFFFFFFF != struct.unpack(">I", data[end - 4:end])[0]:
            raise ValueError("Invalid PNG checksum.")
        seen.add(kind)
        offset = end
        if kind == b"IEND":
            ended = True
            break
    if not ended or offset != len(data) or not {b"IHDR", b"IDAT", b"IEND"} <= seen:
        raise ValueError("Invalid PNG structure or trailing data.")


def _skip_sub_blocks(data: bytes, index: int) -> int:
    while True:
        if index >= len(data):
            raise ValueError("Truncated GIF data.")
        size = data[index]
        index += 1
        if size == 0:
            return index
        index += size


def validate_gif(data: bytes) -> None:
    """Allow image data, graphic control and the NETSCAPE2.0 loop block; reject comments, XMP and trailing data."""
    if data[:6] not in (b"GIF87a", b"GIF89a") or len(data) < 14:
        raise ValueError("Invalid GIF signature.")
    index, flags, frames = 13, data[10], 0
    if flags & 0x80:
        index += 3 << ((flags & 7) + 1)
    while True:
        if index >= len(data):
            raise ValueError("Truncated GIF (no trailer).")
        block = data[index]
        if block == 0x3B:
            if index + 1 != len(data):
                raise ValueError("Data after the GIF trailer.")
            break
        if block == 0x21:
            if index + 2 >= len(data):
                raise ValueError("Truncated GIF extension.")
            label = data[index + 1]
            index += 2
            if label == 0xFE:
                raise ValueError("GIF comment extension; strip metadata before publishing.")
            if label == 0xFF and data[index + 1:index + 1 + data[index]] != b"NETSCAPE2.0":
                raise ValueError("GIF application extension other than NETSCAPE2.0 (for example XMP); strip metadata.")
            index = _skip_sub_blocks(data, index)
        elif block == 0x2C:
            if index + 10 >= len(data):
                raise ValueError("Truncated GIF image descriptor.")
            local = data[index + 9]
            index += 10
            if local & 0x80:
                index += 3 << ((local & 7) + 1)
            index = _skip_sub_blocks(data, index + 1)
            frames += 1
        else:
            raise ValueError(f"Invalid GIF block 0x{block:02x}.")
    if not frames:
        raise ValueError("GIF has no frames.")


def validate_pptx(data: bytes) -> None:
    if data[:8] == OLE_SIGNATURE:
        raise ValueError("Deck is an encrypted or rights-managed container (sensitivity label); publish an unlabeled copy.")
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ValueError("Deck is not a valid PPTX package.")
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        names = package.namelist()
        if "ppt/presentation.xml" not in names:
            raise ValueError("Deck has no ppt/presentation.xml.")
        for name in names:
            low = name.lower()
            if (low.startswith(("ppt/comments/", "docmetadata/")) or low in {"ppt/commentauthors.xml", "ppt/authors.xml",
                                                                           "docprops/custom.xml"}):
                raise ValueError(f"Remove {name} (comments, authors, custom properties or label metadata).")
            if low.endswith((".xml", ".rels")):
                text = package.read(name).decode("utf-8", "replace")
                if "MSIP_Label" in text:
                    raise ValueError(f"{name} carries sensitivity-label metadata; publish an unlabeled copy.")
                scan_text(text, guids=False)


def validate_pdf(data: bytes) -> None:
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        raise ValueError("Invalid PDF header or trailer.")
    text = data.decode("latin-1")
    if "/Encrypt" in text:
        raise ValueError("Encrypted PDF; publish an unprotected copy.")
    scan_text(text, guids=False)
    pages = len(re.findall(r"/Type\s*/Page[^s]", text))
    if pages != 1:
        raise ValueError(f"One-pager has {pages} pages; keep it to one page.")


def validate_markdown(path: Path, text: str) -> None:
    for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text):
        target = target.split(" ", 1)[0].strip("<>")
        if re.match(r"[a-z][a-z0-9+.-]*:", target, re.IGNORECASE) or target.startswith("#"):
            continue
        local = target.split("#", 1)[0]
        if local and not (path.parent / local).exists():
            raise ValueError(f"Markdown link target does not exist: {target}")


def inspect_source(path: Path) -> None:
    relative = path.relative_to(ROOT)
    posix = relative.as_posix()
    name = path.name.casefold()
    if (path.suffix.casefold() in BLOCKED_EXTENSIONS or name in {"authorized_keys", "known_hosts"}
            or name.startswith(("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "known_hosts")) or name.endswith("_rsa")):
        raise ValueError("Certificate/key/SSH material must not be created or tracked.")
    if any(part.casefold() in {".venv", "venv", ".azure", "__pycache__"} for part in relative.parts):
        raise ValueError("Local environments and caches must not be published.")
    if relative.parts[0] == "results" and not posix.startswith("results/sample-run/"):
        raise ValueError("Run folders contain event text; only results/sample-run/ (synthetic) is published.")
    if relative.parts[0] == "data" and posix != "data/synthetic_patient_safety_events.jsonl":
        raise ValueError("Event files stay local; only the synthetic event set is published under data/.")
    if name == ".env" or (name.startswith(".env.") and name != ".env.example") or name.endswith(".local.json"):
        raise ValueError("Populated local configuration must not be published.")
    suffix = path.suffix.casefold()
    if suffix not in TEXT_EXTENSIONS and name not in TEXT_NAMES:
        if posix not in EXPECTED_BINARIES:
            raise ValueError("Unexpected binary or file type; review it and add it to EXPECTED_BINARIES.")
        data = path.read_bytes()
        {".png": validate_png, ".gif": validate_gif, ".pptx": validate_pptx, ".pdf": validate_pdf}[suffix](data)
        return
    text = path.read_text(encoding="utf-8")
    scan_text(text)
    if suffix == ".py":
        ast.parse(text, filename=posix)
    elif suffix == ".json":
        data = json.loads(text)
        if posix == "results/sample-run/summary.json" and "synthetic" not in str(data.get("meta", {}).get("data_note", "")):
            raise ValueError("The published sample run must be synthetic.")
    elif suffix == ".jsonl":
        for number, line in enumerate(text.splitlines(), 1):
            if line.strip():
                try:
                    json.loads(line)
                except json.JSONDecodeError as err:
                    raise ValueError(f"line {number}: {err}") from err
    elif suffix == ".csv":
        list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    elif suffix == ".md":
        validate_markdown(path, text)


def main() -> int:
    try:
        files = repository_files()
    except (OSError, subprocess.CalledProcessError) as err:
        print(f"Repository validation failed: cannot list files with git ({err}).", file=sys.stderr)
        return 1
    errors = []
    for path in files:
        try:
            inspect_source(path)
        except (OSError, ValueError, SyntaxError, UnicodeDecodeError, csv.Error, zipfile.BadZipFile) as err:
            errors.append(f"{path.relative_to(ROOT).as_posix()}: {err}")
    present = {path.relative_to(ROOT).as_posix() for path in files}
    errors += [f"{name}: expected asset is missing" for name in sorted(EXPECTED_BINARIES - present)]
    if errors:
        print("Repository validation failed:\n  " + "\n  ".join(errors), file=sys.stderr)
        return 1
    print(f"Validated {len(files)} files: sources parse, no private identifiers or credentials, "
          f"{len(EXPECTED_BINARIES)} reviewed binaries are metadata-free. No model was called.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
