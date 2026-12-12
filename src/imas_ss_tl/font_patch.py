"""Pure-stdlib TrueType/OpenType (.ttf/.otf -> .ufont) patcher and vertical-metric normalizer.

Unreal Engine 4.24 loads cooked external FontFace assets directly from raw
``<PackagePath>.ufont`` files via FreeType (``FSlateFontCache`` / ``FFreeTypeFace``).
This module reads a user-supplied TrueType/OpenType font file in memory (never
modifying the original), optionally normalizes its ``hhea`` and ``OS/2`` vertical
metrics to match the vanilla Starlit Season 1000-UPM ``FOT-*`` line box
(``ascender=880, descender=-120, lineGap=0``), recalculates table checksums and
``head.checkSumAdjustment`` per the OpenType specification, and stages ``.ufont``
overrides into the mod staging tree.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct
from typing import Any

DEFAULT_FONT_STAGE_ROOT = "StarlitSeason/Content/Widget/Font"
DEFAULT_ASCENDER = 880
DEFAULT_DESCENDER = -120
DEFAULT_LINE_GAP = 0

_VALID_SFNT_VERSIONS = {b"\x00\x01\x00\x00", b"true", b"OTTO"}
_HEAD_CHECKSUM_MAGIC = 0xB1B0AFBA


@dataclass(frozen=True)
class FontMetrics:
    """Vertical metrics extracted from a TrueType/OpenType font's ``hhea`` and ``OS/2`` tables."""

    ascender: int
    descender: int
    line_gap: int
    typo_ascender: int | None = None
    typo_descender: int | None = None
    typo_line_gap: int | None = None
    win_ascent: int | None = None
    win_descent: int | None = None


@dataclass
class CompiledFontAsset:
    """Metadata for a staged ``.ufont`` override file."""

    slot_name: str
    relative_path: str
    path: Path
    source_name: str
    normalized: bool
    size_bytes: int
    sha256: str


def calc_sfnt_checksum(data: bytes | bytearray | memoryview) -> int:
    """Compute a 32-bit unsigned big-endian SFNT table or whole-font checksum."""
    buf = bytes(data)
    pad = (-len(buf)) & 3
    if pad:
        buf += b"\x00" * pad
    total = 0
    for (word,) in struct.iter_unpack(">I", buf):
        total = (total + word) & 0xFFFFFFFF
    return total


def _parse_table_directory(data: bytes | bytearray) -> dict[str, tuple[int, int, int, int]]:
    """Return ``{tag: (dir_entry_offset, checksum, table_offset, table_length)}``."""
    if len(data) < 12:
        raise ValueError("Font data is too short to contain an SFNT offset table.")
    sfnt_ver = bytes(data[:4])
    if sfnt_ver not in _VALID_SFNT_VERSIONS:
        raise ValueError(f"Unsupported SFNT version header: {sfnt_ver!r}")
    num_tables = struct.unpack_from(">H", data, 4)[0]
    dir_end = 12 + num_tables * 16
    if len(data) < dir_end:
        raise ValueError("Font data is truncated inside the SFNT table directory.")

    tables: dict[str, tuple[int, int, int, int]] = {}
    for i in range(num_tables):
        rec_off = 12 + i * 16
        tag_bytes, checksum, offset, length = struct.unpack_from(">4sIII", data, rec_off)
        if offset + length > len(data):
            raise ValueError(f"SFNT table {tag_bytes!r} extends past end of font data.")
        tables[tag_bytes.decode("latin1")] = (rec_off, checksum, offset, length)
    return tables


def read_ttf_vertical_metrics(data: bytes) -> FontMetrics:
    """Read ``hhea`` and (if present) ``OS/2`` vertical metrics from SFNT font bytes."""
    tables = _parse_table_directory(data)
    if "hhea" not in tables:
        raise ValueError("SFNT font is missing required 'hhea' table.")
    _, _, hhea_off, hhea_len = tables["hhea"]
    if hhea_len < 10:
        raise ValueError("SFNT 'hhea' table is truncated.")
    ascender, descender, line_gap = struct.unpack_from(">hhh", data, hhea_off + 4)

    typo_asc = typo_desc = typo_gap = win_asc = win_desc = None
    if "OS/2" in tables:
        _, _, os2_off, os2_len = tables["OS/2"]
        if os2_len >= 78:
            typo_asc, typo_desc, typo_gap, win_asc, win_desc = struct.unpack_from(
                ">hhhHH", data, os2_off + 68
            )

    return FontMetrics(
        ascender=ascender,
        descender=descender,
        line_gap=line_gap,
        typo_ascender=typo_asc,
        typo_descender=typo_desc,
        typo_line_gap=typo_gap,
        win_ascent=win_asc,
        win_descent=win_desc,
    )


def verify_sfnt_checksums(data: bytes) -> bool:
    """Verify every SFNT table checksum and ``head.checkSumAdjustment``."""
    tables = _parse_table_directory(data)
    for tag, (_, stored_cs, offset, length) in tables.items():
        if tag == "head":
            if length < 12:
                return False
            head_buf = bytearray(data[offset : offset + length])
            head_buf[8:12] = b"\x00\x00\x00\x00"
            if calc_sfnt_checksum(head_buf) != stored_cs:
                return False
        else:
            if calc_sfnt_checksum(data[offset : offset + length]) != stored_cs:
                return False

    if "head" in tables:
        _, _, head_off, head_len = tables["head"]
        if head_len < 12:
            return False
        stored_csa = struct.unpack_from(">I", data, head_off + 8)[0]
        zeroed = bytearray(data)
        zeroed[head_off + 8 : head_off + 12] = b"\x00\x00\x00\x00"
        expected_csa = (_HEAD_CHECKSUM_MAGIC - calc_sfnt_checksum(zeroed)) & 0xFFFFFFFF
        if stored_csa != expected_csa:
            return False

    return True


def normalize_ttf_vertical_metrics(
    data: bytes,
    *,
    ascender: int = DEFAULT_ASCENDER,
    descender: int = DEFAULT_DESCENDER,
    line_gap: int = DEFAULT_LINE_GAP,
) -> bytes:
    """Return a copy of ``data`` with normalized ``hhea``/``OS/2`` metrics and valid checksums.

    Updates:
    - ``hhea``: ``ascender``, ``descender``, ``lineGap``
    - ``OS/2`` (when present and ``>= 78`` bytes): ``sTypoAscender``, ``sTypoDescender``,
      ``sTypoLineGap``, ``usWinAscent``, ``usWinDescent``
    - Directory table checksums for every modified table
    - ``head.checkSumAdjustment`` across the entire font binary
    """
    buf = bytearray(data)
    tables = _parse_table_directory(buf)

    if "hhea" not in tables:
        raise ValueError("SFNT font is missing required 'hhea' table.")
    if "head" not in tables:
        raise ValueError("SFNT font is missing required 'head' table.")

    hhea_rec_off, _, hhea_off, hhea_len = tables["hhea"]
    if hhea_len < 10:
        raise ValueError("SFNT 'hhea' table is truncated.")
    struct.pack_into(">hhh", buf, hhea_off + 4, ascender, descender, line_gap)
    hhea_cs = calc_sfnt_checksum(buf[hhea_off : hhea_off + hhea_len])
    struct.pack_into(">I", buf, hhea_rec_off + 4, hhea_cs)

    if "OS/2" in tables:
        os2_rec_off, _, os2_off, os2_len = tables["OS/2"]
        if os2_len >= 78:
            win_ascent = max(0, ascender)
            win_descent = max(0, -descender)
            struct.pack_into(
                ">hhhHH",
                buf,
                os2_off + 68,
                ascender,
                descender,
                line_gap,
                win_ascent,
                win_descent,
            )
            os2_cs = calc_sfnt_checksum(buf[os2_off : os2_off + os2_len])
            struct.pack_into(">I", buf, os2_rec_off + 4, os2_cs)

    head_rec_off, _, head_off, head_len = tables["head"]
    if head_len < 12:
        raise ValueError("SFNT 'head' table is truncated.")

    # Zero head.checkSumAdjustment before recalculating head checksum and whole-font checksum.
    buf[head_off + 8 : head_off + 12] = b"\x00\x00\x00\x00"
    head_cs = calc_sfnt_checksum(buf[head_off : head_off + head_len])
    struct.pack_into(">I", buf, head_rec_off + 4, head_cs)

    whole_cs = calc_sfnt_checksum(buf)
    cs_adjustment = (_HEAD_CHECKSUM_MAGIC - whole_cs) & 0xFFFFFFFF
    struct.pack_into(">I", buf, head_off + 8, cs_adjustment)

    return bytes(buf)


def read_ttf_names(data: bytes) -> dict[int, str]:
    """Read OpenType ``name`` table records keyed by ``nameID`` (preferring Windows UTF-16BE)."""
    tables = _parse_table_directory(data)
    if "name" not in tables:
        raise ValueError("SFNT font is missing required 'name' table.")
    _, _, name_off, name_len = tables["name"]
    if name_len < 6:
        raise ValueError("SFNT 'name' table is truncated.")
    _, count, storage_off = struct.unpack_from(">HHH", data, name_off)
    if 6 + count * 12 > name_len or storage_off > name_len:
        raise ValueError("SFNT 'name' table records extend past table length.")

    names: dict[int, str] = {}
    for i in range(count):
        pid, _eid, _lid, nid, slen, soff = struct.unpack_from(">6H", data, name_off + 6 + i * 12)
        start = name_off + storage_off + soff
        raw = data[start : start + slen]
        if pid in (0, 3):
            text = raw.decode("utf-16-be", errors="replace")
            names[nid] = text
        elif nid not in names:
            names[nid] = raw.decode("mac_roman", errors="replace")
    return names


def _rebuild_sfnt(sfnt_ver: bytes, table_map: dict[str, bytes]) -> bytes:
    """Assemble a valid SFNT binary from ``{tag: raw_bytes}`` with valid checksums."""
    sorted_tags = sorted(table_map.keys())
    num_tables = len(sorted_tags)
    entry_selector = 0
    max_pow2 = 1
    while max_pow2 * 2 <= num_tables:
        max_pow2 *= 2
        entry_selector += 1
    search_range = max_pow2 * 16
    range_shift = num_tables * 16 - search_range

    header = bytearray(12 + num_tables * 16)
    struct.pack_into(
        ">4sHHHH", header, 0, sfnt_ver, num_tables, search_range, entry_selector, range_shift
    )

    body = bytearray()
    head_offset: int | None = None
    for idx, tag in enumerate(sorted_tags):
        tbl = bytearray(table_map[tag])
        offset = len(header) + len(body)
        if tag == "head":
            if len(tbl) < 12:
                raise ValueError("SFNT 'head' table is truncated.")
            head_offset = offset
            tbl[8:12] = b"\x00\x00\x00\x00"
        cs = calc_sfnt_checksum(tbl)
        struct.pack_into(">4sIII", header, 12 + idx * 16, tag.encode("latin1"), cs, offset, len(tbl))
        body.extend(tbl)
        pad = (-len(tbl)) & 3
        if pad:
            body.extend(b"\x00" * pad)

    font = bytearray(header + body)
    if head_offset is not None:
        csa = (_HEAD_CHECKSUM_MAGIC - calc_sfnt_checksum(font)) & 0xFFFFFFFF
        struct.pack_into(">I", font, head_offset + 8, csa)
    return bytes(font)


def rename_ttf_family(
    data: bytes,
    *,
    family_name: str,
    postscript_name: str | None = None,
    unique_id: str | None = None,
    subfamily_name: str | None = None,
    copyright_append: str | None = None,
    copyright_text: str | None = None,
) -> bytes:
    """Return a copy of ``data`` with OFL-safe renamed ``name`` table records and valid checksums.

    Replaces ``nameID`` 1 (Family), 4 (Full Name), 6 (PostScript Name), 16 (Typographic Family),
    and 3 (Unique Identifier) so no Reserved Font Name remains in font identity fields, while
    preserving license (``nameID`` 13/14) and original copyright (``nameID`` 0).
    """
    tables = _parse_table_directory(data)
    if "name" not in tables:
        raise ValueError("SFNT font is missing required 'name' table.")
    if "head" not in tables:
        raise ValueError("SFNT font is missing required 'head' table.")

    ps_name = postscript_name or "".join(ch for ch in family_name if ch.isalnum() or ch == "-")
    uid_val = unique_id or f"1.001;NEKO;{ps_name}"

    _, _, name_off, name_len = tables["name"]
    fmt, count, storage_off = struct.unpack_from(">HHH", data, name_off)
    if fmt != 0:
        raise ValueError(f"Unsupported 'name' table format: {fmt}")

    records: list[tuple[int, int, int, int, bytes]] = []
    for i in range(count):
        pid, eid, lid, nid, slen, soff = struct.unpack_from(">6H", data, name_off + 6 + i * 12)
        start = name_off + storage_off + soff
        raw = data[start : start + slen]
        enc = "utf-16-be" if pid in (0, 3) else "mac_roman"
        cur_text = raw.decode(enc, errors="replace")

        new_text: str | None = None
        if nid in (1, 4, 16):
            new_text = family_name
        elif nid == 6:
            new_text = ps_name
        elif nid == 3:
            new_text = uid_val
        elif nid in (2, 17) and subfamily_name is not None:
            new_text = subfamily_name
        elif nid == 0 and copyright_text is not None:
            new_text = copyright_text
        elif nid == 0 and copyright_append:
            if copyright_append not in cur_text:
                new_text = f"{cur_text}\n{copyright_append}"

        if new_text is not None:
            encoded = new_text.encode(enc, errors="replace")
        else:
            encoded = raw
        records.append((pid, eid, lid, nid, encoded))

    new_storage_off = 6 + len(records) * 12
    name_hdr = bytearray(new_storage_off)
    struct.pack_into(">HHH", name_hdr, 0, 0, len(records), new_storage_off)
    str_blob = bytearray()
    for idx, (pid, eid, lid, nid, encoded) in enumerate(records):
        struct.pack_into(">6H", name_hdr, 6 + idx * 12, pid, eid, lid, nid, len(encoded), len(str_blob))
        str_blob.extend(encoded)

    new_name_table = bytes(name_hdr + str_blob)
    table_map = {
        tag: (new_name_table if tag == "name" else data[off : off + ln])
        for tag, (_, _, off, ln) in tables.items()
    }
    return _rebuild_sfnt(bytes(data[:4]), table_map)


def stage_font_overrides(
    fonts_cfg: dict[str, Any] | None,
    *,
    root: Path,
    staging_dir: Path,
    warnings: list[str],
) -> list[CompiledFontAsset]:
    """Stage configured ``.ufont`` overrides into ``staging_dir``.

    Returns an empty list gracefully when ``fonts_cfg`` is omitted, empty, or lacks
    ``source_ttf`` / ``targets``. Never modifies the original source font file.
    """
    if not fonts_cfg:
        return []

    source_ttf_cfg = fonts_cfg.get("source_ttf")
    targets = fonts_cfg.get("targets") or []
    if not source_ttf_cfg or not targets:
        return []

    src_path = Path(source_ttf_cfg)
    if not src_path.is_absolute():
        src_path = root / src_path
    if not src_path.exists():
        warnings.append(f"[WARN] Font override source missing, skipping font staging: {src_path}")
        return []

    raw_bytes = src_path.read_bytes()
    normalize = bool(fonts_cfg.get("normalize_vertical_metrics", True))
    if normalize:
        ascender = int(fonts_cfg.get("ascender", DEFAULT_ASCENDER))
        descender = int(fonts_cfg.get("descender", DEFAULT_DESCENDER))
        line_gap = int(fonts_cfg.get("line_gap", DEFAULT_LINE_GAP))
        out_bytes = normalize_ttf_vertical_metrics(
            raw_bytes,
            ascender=ascender,
            descender=descender,
            line_gap=line_gap,
        )
    else:
        out_bytes = raw_bytes

    sha256 = hashlib.sha256(out_bytes).hexdigest()
    size_bytes = len(out_bytes)
    stage_root = str(fonts_cfg.get("stage_content_root") or DEFAULT_FONT_STAGE_ROOT)

    staged: list[CompiledFontAsset] = []
    for target_name in targets:
        slot_name = str(target_name).strip()
        if not slot_name:
            continue
        stage_rel = Path(stage_root) / slot_name
        out_path = staging_dir / stage_rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(out_bytes)
        staged.append(
            CompiledFontAsset(
                slot_name=slot_name,
                relative_path=stage_rel.as_posix(),
                path=out_path,
                source_name=src_path.name,
                normalized=normalize,
                size_bytes=size_bytes,
                sha256=sha256,
            )
        )

    return staged
