"""Code generator: reads protocol/packets.toml and emits Python + C++ CCSDS codecs."""

import argparse
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "protocol" / "packets.toml"
PY_OUT = ROOT / "protocol" / "generated" / "packets.py"
CPP_OUT = ROOT / "fsw" / "src" / "packets.hpp"

# (size_bytes, struct_fmt, python_type, cpp_type)
TYPES: dict[str, tuple[int, str, str, str]] = {
    "u8": (1, "B", "int", "std::uint8_t"),
    "u16": (2, "H", "int", "std::uint16_t"),
    "u32": (4, "I", "int", "std::uint32_t"),
    "u64": (8, "Q", "int", "std::uint64_t"),
    "f64": (8, "d", "float", "double"),
}

# CCSDS 133.0-B-2 Space Packet Primary Header (6 bytes = 3 x u16 big-endian)
HEADER_SIZE = 6
SEQ_FLAGS_STANDALONE = 0b11


def _payload_size(fields: list[list[str]]) -> int:
    return sum(TYPES[ftype][0] for _, ftype in fields)


def _packet_type_bit(spec: dict) -> int:
    ptype = spec.get("type", "tm")
    if ptype == "tm":
        return 0
    if ptype == "tc":
        return 1
    raise ValueError(f"unknown packet type '{ptype}' (expected 'tm' or 'tc')")


# Shared Python codec helpers, emitted once above the packets
_PY_HELPERS = '''\
def _check_header(cls: type[Packet], word0: int, word1: int, word2: int) -> None:
    """Raise ValueError unless these three header words belong to a `cls` packet."""
    ver, ptype, sec_hdr, apid = word0 >> 13, (word0 >> 12) & 1, (word0 >> 11) & 1, word0 & 0x7FF
    if ver != CCSDS_VERSION:
        raise ValueError(f"CCSDS version mismatch: got {ver}, expected {CCSDS_VERSION}")
    if ptype != cls.PACKET_TYPE or sec_hdr != 0:
        raise ValueError(f"CCSDS header flags mismatch: type={ptype}, sec={sec_hdr}")
    if apid != cls.APID:
        raise ValueError(f"APID mismatch: got {apid}, expected {cls.APID}")
    if word1 >> 14 != SEQ_FLAGS_STANDALONE:
        raise ValueError(f"unsupported sequence flags: {word1 >> 14}")
    if word2 != cls.PAYLOAD_SIZE - 1:
        raise ValueError(f"payload length mismatch: got {word2 + 1}, expected {cls.PAYLOAD_SIZE}")


def _header_words(data: bytes) -> tuple[int, int, int]:
    if len(data) < HEADER_SIZE:
        raise ValueError(f"packet shorter than {HEADER_SIZE}-byte header")
    return HEADER_STRUCT.unpack_from(data)


def decode_seq(data: bytes) -> int:
    """Extract the 14-bit CCSDS packet sequence count from the 6-byte primary header."""
    return _header_words(data)[1] & 0x3FFF


def decode_any(data: bytes) -> Packet:
    """Decode any known Kestrel CCSDS packet by inspecting its 6-byte header."""
    apid = _header_words(data)[0] & 0x7FF
    cls = _BY_APID.get(apid)
    if cls is None:
        raise ValueError(f"unknown APID: {apid}")
    return cls.decode(data)
'''


def _python_packet(name: str, spec: dict) -> str:
    fields: list[list[str]] = spec["fields"]
    fmt = "".join(TYPES[ftype][1] for _, ftype in fields)
    members = "\n".join(f"    {fname}: {TYPES[ftype][2]}" for fname, ftype in fields)
    values = "\n".join(f"            self.{fname}," for fname, _ in fields)
    return f'''\
@dataclass(frozen=True, slots=True)
class {name}:
    """{spec["doc"]}"""

{members}

    APID: ClassVar[int] = {spec["id"]}
    PACKET_TYPE: ClassVar[int] = {_packet_type_bit(spec)}
    PAYLOAD_SIZE: ClassVar[int] = {_payload_size(fields)}
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + PAYLOAD_SIZE
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">HHH{fmt}")

    def encode(self, seq: int = 0) -> bytes:
        return self._STRUCT.pack(
            (CCSDS_VERSION << 13) | (self.PACKET_TYPE << 12) | self.APID,
            (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF),
            self.PAYLOAD_SIZE - 1,
{values}
        )

    @classmethod
    def decode(cls, data: bytes) -> {name}:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {{cls.ENCODED_SIZE}} bytes, got {{len(data)}}")
        word0, word1, word2, *values = cls._STRUCT.unpack(data)
        _check_header(cls, word0, word1, word2)
        return cls(*values)
'''


def generate_python(version: int, constants: dict[str, list], packets: dict[str, dict]) -> str:
    values = "\n".join(f"{name}: {TYPES[t][2]} = {value}" for name, (t, value) in constants.items())
    classes = "\n\n".join(_python_packet(name, spec) for name, spec in packets.items())
    by_apid = "\n".join(f"    {name}.APID: {name}," for name in packets)
    return f'''\
"""AUTO-GENERATED from protocol/packets.toml — do not edit by hand."""

import struct
from dataclasses import dataclass
from typing import ClassVar

CCSDS_VERSION: int = {version}
HEADER_SIZE: int = {HEADER_SIZE}
HEADER_STRUCT = struct.Struct(">HHH")
SEQ_FLAGS_STANDALONE: int = {SEQ_FLAGS_STANDALONE}

{values}


{classes}

type Packet = {" | ".join(packets)}

_BY_APID: dict[int, type[Packet]] = {{
{by_apid}
}}


{_PY_HELPERS}'''


# Shared C++ codec helpers, emitted once above the packets
_CPP_HELPERS = """\
/// Write the low `size` bytes of `value`, most significant first, and move `off` past them.
inline void write_be(std::span<std::uint8_t> buf, std::size_t& off, std::uint64_t value,
                     std::size_t size) noexcept {
    for (std::size_t i = 0; i < size; ++i) {
        buf[off + i] = static_cast<std::uint8_t>(value >> (8 * (size - 1 - i)));
    }
    off += size;
}

/// Read `size` bytes, most significant first, and move `off` past them.
[[nodiscard]] inline std::uint64_t read_be(std::span<const std::uint8_t> buf, std::size_t& off,
                                           std::size_t size) noexcept {
    std::uint64_t value = 0;
    for (std::size_t i = 0; i < size; ++i) {
        value = (value << 8U) | buf[off + i];
    }
    off += size;
    return value;
}

inline void write_f64(std::span<std::uint8_t> buf, std::size_t& off, double value) noexcept {
    write_be(buf, off, std::bit_cast<std::uint64_t>(value), 8);
}

[[nodiscard]] inline double read_f64(std::span<const std::uint8_t> buf, std::size_t& off) noexcept {
    return std::bit_cast<double>(read_be(buf, off, 8));
}

/// First header word: version (3 bits), type (1), secondary header flag (1, always 0), APID (11).
[[nodiscard]] constexpr std::uint16_t header_word0(std::uint16_t packet_type,
                                                   std::uint16_t apid) noexcept {
    return static_cast<std::uint16_t>(((CCSDS_VERSION & 0x7U) << 13U) |
                                      (std::uint32_t{packet_type} << 12U) | (apid & 0x7FFU));
}

inline void write_header(std::span<std::uint8_t> buf, std::size_t& off, std::uint16_t word0,
                         std::uint16_t seq, std::uint16_t payload_size) noexcept {
    write_be(buf, off, word0, 2);
    write_be(buf, off, (std::uint64_t{SEQ_FLAGS_STANDALONE} << 14U) | (seq & 0x3FFFU), 2);
    write_be(buf, off, payload_size - std::uint64_t{1}, 2);
}

/// True if `data` is exactly one packet with this first word and payload size.
[[nodiscard]] inline bool header_matches(std::span<const std::uint8_t> data, std::uint16_t word0,
                                         std::uint16_t payload_size) noexcept {
    if (data.size() != HEADER_SIZE + payload_size) {
        return false;
    }
    std::size_t off = 0;
    const std::uint64_t got_word0 = read_be(data, off, 2);
    const std::uint64_t got_word1 = read_be(data, off, 2);
    const std::uint64_t got_word2 = read_be(data, off, 2);
    return got_word0 == word0 && (got_word1 >> 14U) == SEQ_FLAGS_STANDALONE &&
           got_word2 == payload_size - std::uint64_t{1};
}
"""


def _cpp_read(ftype: str) -> str:
    if ftype == "f64":
        return "read_f64(data, off)"
    read = f"read_be(data, off, {TYPES[ftype][0]})"
    return read if ftype == "u64" else f"static_cast<{TYPES[ftype][3]}>({read})"


def _cpp_packet(name: str, spec: dict) -> str:
    fields: list[list[str]] = spec["fields"]
    members = "\n".join(
        f"    {TYPES[ftype][3]} {fname} = {'0.0' if ftype == 'f64' else '0'};"
        for fname, ftype in fields
    )
    writes = "\n".join(
        f"        write_f64(buf, off, {fname});"
        if ftype == "f64"
        else f"        write_be(buf, off, {fname}, {TYPES[ftype][0]});"
        for fname, ftype in fields
    )
    reads = "\n".join(f"        pkt.{fname} = {_cpp_read(ftype)};" for fname, ftype in fields)
    decode = f"    [[nodiscard]] static std::optional<{name}>"
    signature = "decode(std::span<const std::uint8_t> data) noexcept {"
    # Break the line where clang-format would
    decode += f" {signature}" if len(f"{decode} {signature}") <= 100 else f"\n    {signature}"
    return f"""\
/// {spec["doc"]}
struct {name} {{
    static constexpr std::uint16_t APID = {spec["id"]};
    static constexpr std::uint16_t PACKET_TYPE = {_packet_type_bit(spec)};
    static constexpr std::uint16_t PAYLOAD_SIZE = {_payload_size(fields)};
    static constexpr std::size_t ENCODED_SIZE = HEADER_SIZE + PAYLOAD_SIZE;
    using Bytes = std::array<std::uint8_t, ENCODED_SIZE>;

{members}

    bool operator==(const {name}&) const = default;

    [[nodiscard]] Bytes encode() const noexcept {{
        return encode_with_seq(0);
    }}

    [[nodiscard]] Bytes encode_with_seq(std::uint16_t seq) const noexcept {{
        Bytes buf{{}};
        std::size_t off = 0;
        write_header(buf, off, header_word0(PACKET_TYPE, APID), seq, PAYLOAD_SIZE);
{writes}
        return buf;
    }}

{decode}
        if (!header_matches(data, header_word0(PACKET_TYPE, APID), PAYLOAD_SIZE)) {{
            return std::nullopt;
        }}
        std::size_t off = HEADER_SIZE;
        {name} pkt;
{reads}
        return pkt;
    }}
}};
"""


def generate_cpp(version: int, constants: dict[str, list], packets: dict[str, dict]) -> str:
    values = "\n".join(
        f"inline constexpr {TYPES[t][3]} {name} = {value};"
        for name, (t, value) in constants.items()
    )
    structs = "\n".join(_cpp_packet(name, spec) for name, spec in packets.items())
    return f"""\
// AUTO-GENERATED from protocol/packets.toml — do not edit by hand.
#pragma once

#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

namespace kestrel {{

inline constexpr std::uint16_t CCSDS_VERSION = {version};
inline constexpr std::size_t HEADER_SIZE = {HEADER_SIZE};
inline constexpr std::uint16_t SEQ_FLAGS_STANDALONE = {SEQ_FLAGS_STANDALONE};

{values}

{_CPP_HELPERS}
{structs}
}} // namespace kestrel
"""


def _validate_schema(constants: dict[str, list], packets: dict[str, dict]) -> None:
    for cname, entry in constants.items():
        if len(entry) != 2 or entry[0] not in TYPES:
            raise ValueError(f"invalid constant definition for {cname}: {entry!r}")
    seen_ids: dict[int, str] = {}
    for name, spec in packets.items():
        apid = int(spec["id"])
        if not (0 <= apid <= 0x7FF):
            raise ValueError(f"APID {apid} for {name} out of 11-bit CCSDS range (0..2047)")
        if apid in seen_ids:
            raise ValueError(f"duplicate APID {apid} for {seen_ids[apid]} and {name}")
        seen_ids[apid] = name
        _packet_type_bit(spec)
        if not spec["fields"]:
            raise ValueError(f"packet {name} must have at least one field")
        for fname, ftype in spec["fields"]:
            if ftype not in TYPES:
                raise ValueError(f"unknown field type '{ftype}' for {name}.{fname}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Python and C++ CCSDS packet codecs")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify generated files are up to date without modifying them",
    )
    args = parser.parse_args()

    with SCHEMA_PATH.open("rb") as f:
        schema = tomllib.load(f)

    version = int(schema["version"])
    constants: dict[str, list] = schema.get("constants", {})
    packets: dict[str, dict] = schema["packets"]
    _validate_schema(constants, packets)

    outputs = {
        PY_OUT: generate_python(version, constants, packets),
        CPP_OUT: generate_cpp(version, constants, packets),
    }

    if args.check:
        stale = [
            str(path.relative_to(ROOT))
            for path, src in outputs.items()
            if not path.exists() or path.read_text(encoding="utf-8") != src
        ]
        if stale:
            print(
                f"Generated protocol files are out of date ({', '.join(stale)}). "
                "Run `just gen-protocol`.",
                file=sys.stderr,
            )
            sys.exit(1)
        return

    for path, src in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    print(f"Generated {', '.join(str(path.relative_to(ROOT)) for path in outputs)}")


if __name__ == "__main__":
    main()
