"""Unreal Engine 4 `.locres` binary parser and compiler.

Implements Unreal Engine's FTextLocalizationResource binary format:
- Version 1 (Compact): deduplicated string table + namespace/key hierarchy.
- Version 2 (Optimized): string table with reference counts + FTextKey hashes.
- Version 3 (Optimized_CityHash64_UTF16): read support (and v1/v2 write support).

Reference: Unreal Engine `Runtime/Core/Private/Internationalization/TextLocalizationResource.cpp`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
import struct
import zlib

LOCRES_MAGIC = bytes([
    0x0E, 0x14, 0x74, 0x75, 0x67, 0x4A, 0x03, 0xFC,
    0x4A, 0x15, 0x90, 0x9D, 0xC3, 0x37, 0x7F, 0x1B,
])

VERSION_LEGACY = 0
VERSION_COMPACT = 1
VERSION_OPTIMIZED = 2
VERSION_OPTIMIZED_CITYHASH64 = 3


class LocresError(ValueError):
    """Raised when a `.locres` file is malformed or uses an unsupported layout."""


@dataclass
class LocresEntry:
    """A single localized string entry inside a `.locres` resource."""

    namespace: str
    key: str
    text: str
    source_hash: int = 0

    def ensure_source_hash(self, source_text: str | None = None) -> int:
        if self.source_hash:
            return self.source_hash
        return ue4_str_crc32(source_text if source_text is not None else self.text)


@dataclass
class LocresResource:
    """In-memory representation of an Unreal Engine `.locres` localization file."""

    version: int = VERSION_OPTIMIZED
    entries: list[LocresEntry] = field(default_factory=list)

    def namespaces(self) -> list[str]:
        seen: dict[str, None] = {}
        for entry in self.entries:
            seen.setdefault(entry.namespace, None)
        return list(seen.keys())

    def to_mapping(self) -> dict[tuple[str, str], LocresEntry]:
        return {(e.namespace, e.key): e for e in self.entries}


def ue4_str_crc32(text: str) -> int:
    """Compute Unreal Engine's `FCrc::StrCrc32` over a Unicode string.

    UE4 hashes each character as a 4-byte little-endian unsigned integer using
    the standard IEEE 802.3 CRC-32 polynomial.
    """
    if not text:
        return 0
    buf = bytearray()
    for ch in text:
        buf.extend(struct.pack("<I", ord(ch)))
    return zlib.crc32(buf) & 0xFFFFFFFF


def _read_exact(stream: BytesIO, size: int) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise LocresError(
            f"Unexpected end of .locres stream: expected {size} bytes, got {len(data)}."
        )
    return data


def _read_fstring(stream: BytesIO) -> str:
    (length,) = struct.unpack("<i", _read_exact(stream, 4))
    if length == 0:
        return ""
    if length > 0:
        raw = _read_exact(stream, length)
        if raw.endswith(b"\x00"):
            raw = raw[:-1]
        return raw.decode("latin-1")
    utf16_chars = -length
    raw = _read_exact(stream, utf16_chars * 2)
    if raw.endswith(b"\x00\x00"):
        raw = raw[:-2]
    try:
        return raw.decode("utf-16-le")
    except UnicodeDecodeError as exc:
        raise LocresError(f"Invalid UTF-16LE FString payload: {exc}") from exc


def _write_fstring(stream: BytesIO, text: str) -> None:
    if not text:
        stream.write(struct.pack("<i", 0))
        return
    if all(ord(ch) < 128 for ch in text):
        encoded = text.encode("ascii") + b"\x00"
        stream.write(struct.pack("<i", len(encoded)))
        stream.write(encoded)
    else:
        encoded = text.encode("utf-16-le") + b"\x00\x00"
        char_count = len(encoded) // 2
        stream.write(struct.pack("<i", -char_count))
        stream.write(encoded)


def _read_text_key(stream: BytesIO, version: int) -> str:
    if version >= VERSION_OPTIMIZED:
        # FTextKey stores a 32-bit hash before the FString in v2/v3.
        _read_exact(stream, 4)
    return _read_fstring(stream)


def _write_text_key(stream: BytesIO, text: str, version: int) -> None:
    if version >= VERSION_OPTIMIZED:
        stream.write(struct.pack("<I", ue4_str_crc32(text)))
    _write_fstring(stream, text)


def parse_locres_bytes(data: bytes) -> LocresResource:
    """Parse raw `.locres` bytes into a :class:`LocresResource`."""
    stream = BytesIO(data)
    if len(data) < len(LOCRES_MAGIC) + 1:
        raise LocresError("Data is too short to be a valid UE4 .locres file.")

    magic = _read_exact(stream, len(LOCRES_MAGIC))
    if magic != LOCRES_MAGIC:
        raise LocresError("Invalid .locres magic header (not a UE4 v1+ LocRes file).")

    (version,) = struct.unpack("<B", _read_exact(stream, 1))
    if version not in (VERSION_COMPACT, VERSION_OPTIMIZED, VERSION_OPTIMIZED_CITYHASH64):
        raise LocresError(f"Unsupported .locres format version: {version}.")

    (string_table_offset,) = struct.unpack("<q", _read_exact(stream, 8))
    if string_table_offset < 0 or string_table_offset >= len(data):
        raise LocresError(
            f"Invalid localized string table offset {string_table_offset} "
            f"for payload size {len(data)}."
        )

    entries_start = stream.tell()

    # Read localized string table first so we can resolve indices immediately.
    stream.seek(string_table_offset)
    (string_count,) = struct.unpack("<I", _read_exact(stream, 4))
    string_table: list[str] = []
    for _ in range(string_count):
        value = _read_fstring(stream)
        if version >= VERSION_OPTIMIZED:
            # RefCount (int32)
            _read_exact(stream, 4)
        string_table.append(value)

    # Read namespace -> key table.
    stream.seek(entries_start)
    if version >= VERSION_OPTIMIZED:
        # Total localized entries count (uint32)
        _read_exact(stream, 4)

    (namespace_count,) = struct.unpack("<I", _read_exact(stream, 4))
    entries: list[LocresEntry] = []

    for _ in range(namespace_count):
        namespace = _read_text_key(stream, version)
        (key_count,) = struct.unpack("<I", _read_exact(stream, 4))
        for _ in range(key_count):
            key = _read_text_key(stream, version)
            (source_hash,) = struct.unpack("<I", _read_exact(stream, 4))
            (string_index,) = struct.unpack("<i", _read_exact(stream, 4))
            if string_index < 0 or string_index >= len(string_table):
                raise LocresError(
                    f"String index {string_index} out of bounds "
                    f"(table size {len(string_table)}) for {namespace}::{key}."
                )
            entries.append(
                LocresEntry(
                    namespace=namespace,
                    key=key,
                    text=string_table[string_index],
                    source_hash=source_hash,
                )
            )

    return LocresResource(version=version, entries=entries)


def build_locres_bytes(
    entries: list[LocresEntry],
    *,
    version: int = VERSION_OPTIMIZED,
) -> bytes:
    """Serialize localized entries into a valid UE4 `.locres` binary payload."""
    if version not in (VERSION_COMPACT, VERSION_OPTIMIZED):
        raise LocresError(
            f"Writing .locres version {version} is not supported; use 1 (Compact) or 2 (Optimized)."
        )

    # Group entries by namespace while preserving deterministic insertion order.
    grouped: dict[str, list[LocresEntry]] = {}
    for entry in entries:
        grouped.setdefault(entry.namespace, []).append(entry)

    # Deduplicate localized strings and track reference counts.
    string_to_index: dict[str, int] = {}
    string_table: list[str] = []
    ref_counts: list[int] = []

    resolved_indices: dict[tuple[str, str], int] = {}
    for namespace, ns_entries in grouped.items():
        for entry in ns_entries:
            idx = string_to_index.get(entry.text)
            if idx is None:
                idx = len(string_table)
                string_to_index[entry.text] = idx
                string_table.append(entry.text)
                ref_counts.append(1)
            else:
                ref_counts[idx] += 1
            resolved_indices[(namespace, entry.key)] = idx

    body = BytesIO()
    if version >= VERSION_OPTIMIZED:
        total_entries = sum(len(v) for v in grouped.values())
        body.write(struct.pack("<I", total_entries))

    body.write(struct.pack("<I", len(grouped)))
    for namespace, ns_entries in grouped.items():
        _write_text_key(body, namespace, version)
        body.write(struct.pack("<I", len(ns_entries)))
        for entry in ns_entries:
            _write_text_key(body, entry.key, version)
            body.write(struct.pack("<I", entry.source_hash & 0xFFFFFFFF))
            idx = resolved_indices[(namespace, entry.key)]
            body.write(struct.pack("<i", idx))

    body_bytes = body.getvalue()
    # Header size = 16 (magic) + 1 (version) + 8 (int64 offset) = 25 bytes
    header_size = len(LOCRES_MAGIC) + 1 + 8
    string_table_offset = header_size + len(body_bytes)

    out = BytesIO()
    out.write(LOCRES_MAGIC)
    out.write(struct.pack("<B", version))
    out.write(struct.pack("<q", string_table_offset))
    out.write(body_bytes)

    out.write(struct.pack("<I", len(string_table)))
    for text, ref_count in zip(string_table, ref_counts):
        _write_fstring(out, text)
        if version >= VERSION_OPTIMIZED:
            out.write(struct.pack("<i", ref_count))

    return out.getvalue()


def read_locres(path: str | Path) -> LocresResource:
    """Read and parse a `.locres` file from disk."""
    return parse_locres_bytes(Path(path).read_bytes())


def write_locres(
    path: str | Path,
    entries: list[LocresEntry],
    *,
    version: int = VERSION_OPTIMIZED,
) -> Path:
    """Write entries to a `.locres` file on disk."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(build_locres_bytes(entries, version=version))
    return target
