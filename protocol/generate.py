"""Code generator: reads protocol/packets.toml and emits Python + C++23 codecs."""

import argparse
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "protocol" / "packets.toml"
PY_OUT = ROOT / "protocol" / "generated" / "packets.py"
CPP_OUT = ROOT / "fsw" / "include" / "kestrel" / "packets.hpp"

# (size_bytes, struct_fmt, python_type, cpp_type)
TYPES: dict[str, tuple[int, str, str, str]] = {
    "u8": (1, "B", "int", "std::uint8_t"),
    "u16": (2, "H", "int", "std::uint16_t"),
    "u32": (4, "I", "int", "std::uint32_t"),
    "u64": (8, "Q", "int", "std::uint64_t"),
    "f64": (8, "d", "float", "double"),
}

HEADER_SIZE = 4  # u8 version, u8 packet_id, u16 payload_len


def _payload_size(fields: list[list[str]]) -> int:
    return sum(TYPES[ftype][0] for _, ftype in fields)


def generate_python(version: int, packets: dict[str, dict]) -> str:
    lines: list[str] = [
        '"""AUTO-GENERATED from protocol/packets.toml — do not edit by hand."""',
        "",
        "import struct",
        "from dataclasses import dataclass",
        "from typing import ClassVar",
        "",
        f"PROTOCOL_VERSION: int = {version}",
        f"HEADER_SIZE: int = {HEADER_SIZE}",
        'HEADER_STRUCT = struct.Struct(">BBH")',
        "",
    ]

    for name, spec in packets.items():
        pkt_id = int(spec["id"])
        doc = spec.get("doc", "")
        fields: list[list[str]] = spec["fields"]
        fmt = ">" + "".join(TYPES[ftype][1] for _, ftype in fields)
        payload_size = _payload_size(fields)
        field_args = ", ".join(f"self.{fname}" for fname, _ in fields)

        lines.append("")
        lines.append("@dataclass(frozen=True, slots=True)")
        lines.append(f"class {name}:")
        if doc:
            lines.append(f'    """{doc}"""')
            lines.append("")
        for fname, ftype in fields:
            lines.append(f"    {fname}: {TYPES[ftype][2]}")
        lines.append("")
        lines.append(f"    PACKET_ID: ClassVar[int] = {pkt_id}")
        lines.append(f"    PAYLOAD_SIZE: ClassVar[int] = {payload_size}")
        lines.append(f"    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + {payload_size}")
        lines.append(f'    _STRUCT: ClassVar[struct.Struct] = struct.Struct("{fmt}")')
        lines.append("")
        lines.append("    def encode(self) -> bytes:")
        lines.append(
            "        header = HEADER_STRUCT.pack(PROTOCOL_VERSION, self.PACKET_ID, self.PAYLOAD_SIZE)"
        )
        single_pack = f"        return header + self._STRUCT.pack({field_args})"
        if len(single_pack) <= 100:
            lines.append(single_pack)
        else:
            lines.append("        return header + self._STRUCT.pack(")
            for fname, _ in fields:
                lines.append(f"            self.{fname},")
            lines.append("        )")
        lines.append("")
        lines.append("    @classmethod")
        lines.append(f"    def decode(cls, data: bytes) -> {name}:")
        lines.append("        if len(data) != cls.ENCODED_SIZE:")
        lines.append(
            '            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")'
        )
        lines.append("        ver, pkt_id, payload_len = HEADER_STRUCT.unpack_from(data, 0)")
        lines.append("        if ver != PROTOCOL_VERSION:")
        lines.append(
            '            raise ValueError(f"version mismatch: got {ver}, expected {PROTOCOL_VERSION}")'
        )
        lines.append("        if pkt_id != cls.PACKET_ID:")
        lines.append(
            '            raise ValueError(f"packet id mismatch: got {pkt_id}, expected {cls.PACKET_ID}")'
        )
        lines.append("        if payload_len != cls.PAYLOAD_SIZE:")
        lines.append("            raise ValueError(")
        lines.append(
            '                f"payload length mismatch: got {payload_len}, expected {cls.PAYLOAD_SIZE}"'
        )
        lines.append("            )")
        lines.append("        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))")
        lines.append("")

    union_names = " | ".join(packets.keys())
    lines.append("")
    lines.append(f"type Packet = {union_names}")
    lines.append("")
    lines.append("_BY_ID: dict[int, type[Packet]] = {")
    for name in packets:
        lines.append(f"    {name}.PACKET_ID: {name},")
    lines.append("}")
    lines.append("")
    lines.append("")
    lines.append("def decode_any(data: bytes) -> Packet:")
    lines.append('    """Decode any known Kestrel packet by inspecting its 4-byte header."""')
    lines.append("    if len(data) < HEADER_SIZE:")
    lines.append('        raise ValueError(f"packet shorter than {HEADER_SIZE}-byte header")')
    lines.append("    _, pkt_id, _ = HEADER_STRUCT.unpack_from(data, 0)")
    lines.append("    cls = _BY_ID.get(pkt_id)")
    lines.append("    if cls is None:")
    lines.append('        raise ValueError(f"unknown packet id: {pkt_id}")')
    lines.append("    return cls.decode(data)")
    lines.append("")

    return "\n".join(lines)


def generate_cpp(version: int, packets: dict[str, dict]) -> str:
    lines: list[str] = [
        "// AUTO-GENERATED from protocol/packets.toml — do not edit by hand.",
        "#pragma once",
        "",
        "#include <array>",
        "#include <bit>",
        "#include <cstddef>",
        "#include <cstdint>",
        "#include <optional>",
        "#include <span>",
        "",
        "namespace kestrel::proto {",
        "",
        f"inline constexpr std::uint8_t kProtocolVersion = {version};",
        f"inline constexpr std::size_t kHeaderSize = {HEADER_SIZE};",
        "",
        "namespace detail {",
        "",
        "inline void write_u8(std::span<std::uint8_t> buf, std::size_t &off, std::uint8_t v) {",
        "    buf[off++] = v;",
        "}",
        "",
        "inline void write_u16(std::span<std::uint8_t> buf, std::size_t &off, std::uint16_t v) {",
        "    buf[off++] = static_cast<std::uint8_t>(v >> 8);",
        "    buf[off++] = static_cast<std::uint8_t>(v & 0xFFU);",
        "}",
        "",
        "inline void write_u32(std::span<std::uint8_t> buf, std::size_t &off, std::uint32_t v) {",
        "    for (int shift = 24; shift >= 0; shift -= 8) {",
        "        buf[off++] = static_cast<std::uint8_t>((v >> shift) & 0xFFU);",
        "    }",
        "}",
        "",
        "inline void write_u64(std::span<std::uint8_t> buf, std::size_t &off, std::uint64_t v) {",
        "    for (int shift = 56; shift >= 0; shift -= 8) {",
        "        buf[off++] = static_cast<std::uint8_t>((v >> shift) & 0xFFU);",
        "    }",
        "}",
        "",
        "inline void write_f64(std::span<std::uint8_t> buf, std::size_t &off, double v) {",
        "    write_u64(buf, off, std::bit_cast<std::uint64_t>(v));",
        "}",
        "",
        "inline std::uint8_t read_u8(std::span<const std::uint8_t> buf, std::size_t &off) {",
        "    return buf[off++];",
        "}",
        "",
        "inline std::uint16_t read_u16(std::span<const std::uint8_t> buf, std::size_t &off) {",
        "    const auto hi = static_cast<std::uint16_t>(buf[off++]);",
        "    const auto lo = static_cast<std::uint16_t>(buf[off++]);",
        "    return static_cast<std::uint16_t>((hi << 8) | lo);",
        "}",
        "",
        "inline std::uint32_t read_u32(std::span<const std::uint8_t> buf, std::size_t &off) {",
        "    std::uint32_t v = 0;",
        "    for (int i = 0; i < 4; ++i) {",
        "        v = (v << 8) | static_cast<std::uint32_t>(buf[off++]);",
        "    }",
        "    return v;",
        "}",
        "",
        "inline std::uint64_t read_u64(std::span<const std::uint8_t> buf, std::size_t &off) {",
        "    std::uint64_t v = 0;",
        "    for (int i = 0; i < 8; ++i) {",
        "        v = (v << 8) | static_cast<std::uint64_t>(buf[off++]);",
        "    }",
        "    return v;",
        "}",
        "",
        "inline double read_f64(std::span<const std::uint8_t> buf, std::size_t &off) {",
        "    return std::bit_cast<double>(read_u64(buf, off));",
        "}",
        "",
        "} // namespace detail",
        "",
    ]

    for name, spec in packets.items():
        pkt_id = int(spec["id"])
        doc = spec.get("doc", "")
        fields: list[list[str]] = spec["fields"]
        payload_size = _payload_size(fields)

        if doc:
            lines.append(f"// {doc}")
        lines.append(f"struct {name} {{")
        lines.append(f"    static constexpr std::uint8_t kId = {pkt_id};")
        lines.append(f"    static constexpr std::uint16_t kPayloadSize = {payload_size};")
        lines.append("    static constexpr std::size_t kEncodedSize = kHeaderSize + kPayloadSize;")
        lines.append("")
        for fname, ftype in fields:
            lines.append(f"    {TYPES[ftype][3]} {fname}{{}};")
        lines.append("")
        lines.append("    [[nodiscard]] std::array<std::uint8_t, kEncodedSize> encode() const {")
        lines.append("        std::array<std::uint8_t, kEncodedSize> buf{};")
        lines.append("        std::size_t off = 0;")
        lines.append("        detail::write_u8(buf, off, kProtocolVersion);")
        lines.append("        detail::write_u8(buf, off, kId);")
        lines.append("        detail::write_u16(buf, off, kPayloadSize);")
        for fname, ftype in fields:
            lines.append(f"        detail::write_{ftype}(buf, off, {fname});")
        lines.append("        return buf;")
        lines.append("    }")
        lines.append("")
        lines.append(
            f"    [[nodiscard]] static std::optional<{name}> decode("
            "std::span<const std::uint8_t> data) {"
        )
        lines.append("        if (data.size() != kEncodedSize) {")
        lines.append("            return std::nullopt;")
        lines.append("        }")
        lines.append("        std::size_t off = 0;")
        lines.append("        const auto ver = detail::read_u8(data, off);")
        lines.append("        const auto id = detail::read_u8(data, off);")
        lines.append("        const auto len = detail::read_u16(data, off);")
        lines.append("        if (ver != kProtocolVersion || id != kId || len != kPayloadSize) {")
        lines.append("            return std::nullopt;")
        lines.append("        }")
        lines.append(f"        {name} pkt{{}};")
        for fname, ftype in fields:
            lines.append(f"        pkt.{fname} = detail::read_{ftype}(data, off);")
        lines.append("        return pkt;")
        lines.append("    }")
        lines.append("};")
        lines.append("")

    lines.append("} // namespace kestrel::proto")
    lines.append("")
    return "\n".join(lines)


def _validate_schema(packets: dict[str, dict]) -> None:
    seen_ids: dict[int, str] = {}
    for name, spec in packets.items():
        pkt_id = int(spec["id"])
        if pkt_id in seen_ids:
            raise ValueError(f"duplicate packet id {pkt_id} for {seen_ids[pkt_id]} and {name}")
        seen_ids[pkt_id] = name
        for fname, ftype in spec["fields"]:
            if ftype not in TYPES:
                raise ValueError(f"unknown field type '{ftype}' for {name}.{fname}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Python and C++23 packet codecs")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify generated files are up to date without modifying them",
    )
    args = parser.parse_args()

    with SCHEMA_PATH.open("rb") as f:
        schema = tomllib.load(f)

    version = int(schema["version"])
    packets: dict[str, dict] = schema["packets"]
    _validate_schema(packets)

    py_src = generate_python(version, packets)
    cpp_src = generate_cpp(version, packets)

    if args.check:
        stale: list[str] = []
        if not PY_OUT.exists() or PY_OUT.read_text(encoding="utf-8") != py_src:
            stale.append(str(PY_OUT.relative_to(ROOT)))
        if not CPP_OUT.exists() or CPP_OUT.read_text(encoding="utf-8") != cpp_src:
            stale.append(str(CPP_OUT.relative_to(ROOT)))
        if stale:
            print(
                f"Generated protocol files are out of date ({', '.join(stale)}). "
                "Run `just gen-protocol`.",
                file=sys.stderr,
            )
            sys.exit(1)
        return

    PY_OUT.parent.mkdir(parents=True, exist_ok=True)
    CPP_OUT.parent.mkdir(parents=True, exist_ok=True)

    PY_OUT.write_text(py_src, encoding="utf-8")
    CPP_OUT.write_text(cpp_src, encoding="utf-8")
    print(f"Generated {PY_OUT.relative_to(ROOT)} and {CPP_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
