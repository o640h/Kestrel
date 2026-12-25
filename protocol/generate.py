"""Code generator: reads protocol/packets.toml and emits Python + Rust CCSDS codecs."""

import argparse
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "protocol" / "packets.toml"
PY_OUT = ROOT / "protocol" / "generated" / "packets.py"
RS_OUT = ROOT / "fsw" / "src" / "packets.rs"

# (size_bytes, struct_fmt, python_type, rust_type)
TYPES: dict[str, tuple[int, str, str, str]] = {
    "u8": (1, "B", "int", "u8"),
    "u16": (2, "H", "int", "u16"),
    "u32": (4, "I", "int", "u32"),
    "u64": (8, "Q", "int", "u64"),
    "f64": (8, "d", "float", "f64"),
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


def generate_python(version: int, constants: dict[str, list], packets: dict[str, dict]) -> str:
    lines: list[str] = [
        '"""AUTO-GENERATED from protocol/packets.toml — do not edit by hand."""',
        "",
        "import struct",
        "from dataclasses import dataclass",
        "from typing import ClassVar",
        "",
        f"CCSDS_VERSION: int = {version}",
        f"HEADER_SIZE: int = {HEADER_SIZE}",
        'HEADER_STRUCT = struct.Struct(">HHH")',
        f"SEQ_FLAGS_STANDALONE: int = {SEQ_FLAGS_STANDALONE}",
        "",
    ]

    if constants:
        for cname, (ctype, cval) in constants.items():
            py_type = TYPES[ctype][2]
            lines.append(f"{cname}: {py_type} = {cval}")
        lines.append("")

    for name, spec in packets.items():
        apid = int(spec["id"])
        type_bit = _packet_type_bit(spec)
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
        lines.append(f"    APID: ClassVar[int] = {apid}")
        lines.append(f"    PACKET_ID: ClassVar[int] = {apid}")
        lines.append(f"    PACKET_TYPE: ClassVar[int] = {type_bit}")
        lines.append(f"    PAYLOAD_SIZE: ClassVar[int] = {payload_size}")
        lines.append(f"    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + {payload_size}")
        lines.append(f'    _STRUCT: ClassVar[struct.Struct] = struct.Struct("{fmt}")')
        lines.append("")
        lines.append("    def encode(self, seq: int = 0) -> bytes:")
        lines.append(
            "        word0 = ((CCSDS_VERSION & 0x7) << 13) | (self.PACKET_TYPE << 12) | (self.APID & 0x7FF)"
        )
        lines.append("        word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF)")
        lines.append("        word2 = self.PAYLOAD_SIZE - 1")
        lines.append("        header = HEADER_STRUCT.pack(word0, word1, word2)")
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
        lines.append("        word0, word1, word2 = HEADER_STRUCT.unpack_from(data, 0)")
        lines.append("        ver = (word0 >> 13) & 0x7")
        lines.append("        ptype = (word0 >> 12) & 0x1")
        lines.append("        sec_hdr = (word0 >> 11) & 0x1")
        lines.append("        apid = word0 & 0x7FF")
        lines.append("        seq_flags = (word1 >> 14) & 0x3")
        lines.append("        if ver != CCSDS_VERSION:")
        lines.append(
            '            raise ValueError(f"CCSDS version mismatch: got {ver}, expected {CCSDS_VERSION}")'
        )
        lines.append("        if ptype != cls.PACKET_TYPE or sec_hdr != 0:")
        lines.append(
            '            raise ValueError(f"CCSDS header flags mismatch: type={ptype}, sec={sec_hdr}")'
        )
        lines.append("        if apid != cls.APID:")
        lines.append(
            '            raise ValueError(f"APID mismatch: got {apid}, expected {cls.APID}")'
        )
        lines.append("        if seq_flags != SEQ_FLAGS_STANDALONE:")
        lines.append('            raise ValueError(f"unsupported sequence flags: {seq_flags}")')
        lines.append("        if word2 != cls.PAYLOAD_SIZE - 1:")
        lines.append("            raise ValueError(")
        lines.append(
            '                f"payload length mismatch: got {word2 + 1}, expected {cls.PAYLOAD_SIZE}"'
        )
        lines.append("            )")
        lines.append("        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))")
        lines.append("")

    union_names = " | ".join(packets.keys())
    lines.append("")
    lines.append(f"type Packet = {union_names}")
    lines.append("")
    lines.append("_BY_APID: dict[int, type[Packet]] = {")
    for name in packets:
        lines.append(f"    {name}.APID: {name},")
    lines.append("}")
    lines.append("")
    lines.append("")
    lines.append("def decode_seq(data: bytes) -> int:")
    lines.append(
        '    """Extract the 14-bit CCSDS packet sequence count from the 6-byte primary header."""'
    )
    lines.append("    if len(data) < HEADER_SIZE:")
    lines.append('        raise ValueError(f"packet shorter than {HEADER_SIZE}-byte header")')
    lines.append("    _, word1, _ = HEADER_STRUCT.unpack_from(data, 0)")
    lines.append("    return word1 & 0x3FFF")
    lines.append("")
    lines.append("")
    lines.append("def decode_any(data: bytes) -> Packet:")
    lines.append('    """Decode any known Kestrel CCSDS packet by inspecting its 6-byte header."""')
    lines.append("    if len(data) < HEADER_SIZE:")
    lines.append('        raise ValueError(f"packet shorter than {HEADER_SIZE}-byte header")')
    lines.append("    word0, _, _ = HEADER_STRUCT.unpack_from(data, 0)")
    lines.append("    apid = word0 & 0x7FF")
    lines.append("    cls = _BY_APID.get(apid)")
    lines.append("    if cls is None:")
    lines.append('        raise ValueError(f"unknown APID: {apid}")')
    lines.append("    return cls.decode(data)")
    lines.append("")

    return "\n".join(lines)


def generate_rust(version: int, constants: dict[str, list], packets: dict[str, dict]) -> str:
    lines: list[str] = [
        "// AUTO-GENERATED from protocol/packets.toml — do not edit by hand.",
        "",
        f"pub const CCSDS_VERSION: u16 = {version};",
        f"pub const HEADER_SIZE: usize = {HEADER_SIZE};",
        f"pub const SEQ_FLAGS_STANDALONE: u16 = {SEQ_FLAGS_STANDALONE};",
        "",
    ]

    if constants:
        for cname, (ctype, cval) in constants.items():
            rs_type = TYPES[ctype][3]
            lines.append(f"pub const {cname}: {rs_type} = {cval};")
        lines.append("")

    lines.extend(
        [
            "fn write_bytes<const N: usize>(buf: &mut [u8], off: &mut usize, bytes: [u8; N]) {",
            "    buf[*off..*off + N].copy_from_slice(&bytes);",
            "    *off += N;",
            "}",
            "",
            "fn read_bytes<const N: usize>(buf: &[u8], off: &mut usize) -> [u8; N] {",
            "    let mut out = [0u8; N];",
            "    out.copy_from_slice(&buf[*off..*off + N]);",
            "    *off += N;",
            "    out",
            "}",
            "",
            "/// Extract the 14-bit CCSDS packet sequence count from the 6-byte primary header.",
            "#[must_use]",
            "pub fn decode_seq(data: &[u8]) -> Option<u16> {",
            "    if data.len() < HEADER_SIZE {",
            "        return None;",
            "    }",
            "    let word1 = u16::from_be_bytes([data[2], data[3]]);",
            "    Some(word1 & 0x3FFF)",
            "}",
            "",
        ]
    )

    for name, spec in packets.items():
        apid = int(spec["id"])
        type_bit = _packet_type_bit(spec)
        doc = spec.get("doc", "")
        fields: list[list[str]] = spec["fields"]
        payload_size = _payload_size(fields)

        if doc:
            lines.append(f"/// {doc}")
        lines.append("#[derive(Debug, Clone, Copy, PartialEq)]")
        lines.append(f"pub struct {name} {{")
        for fname, ftype in fields:
            lines.append(f"    pub {fname}: {TYPES[ftype][3]},")
        lines.append("}")
        lines.append("")
        lines.append(f"impl {name} {{")
        lines.append(f"    pub const APID: u16 = {apid};")
        lines.append(f"    pub const PACKET_TYPE: u16 = {type_bit};")
        lines.append(f"    pub const PAYLOAD_SIZE: u16 = {payload_size};")
        lines.append(
            "    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;"
        )
        lines.append("")
        lines.append("    #[must_use]")
        lines.append("    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {")
        lines.append("        self.encode_with_seq(0)")
        lines.append("    }")
        lines.append("")
        lines.append("    #[must_use]")
        lines.append("    pub fn encode_with_seq(&self, seq: u16) -> [u8; Self::ENCODED_SIZE] {")
        lines.append("        let mut buf = [0u8; Self::ENCODED_SIZE];")
        lines.append("        let mut off = 0;")
        lines.append("        let word0 =")
        lines.append(
            "            ((CCSDS_VERSION & 0x7) << 13) | (Self::PACKET_TYPE << 12) | (Self::APID & 0x7FF);"
        )
        lines.append("        let word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF);")
        lines.append("        let word2 = Self::PAYLOAD_SIZE - 1;")
        lines.append("        write_bytes(&mut buf, &mut off, word0.to_be_bytes());")
        lines.append("        write_bytes(&mut buf, &mut off, word1.to_be_bytes());")
        lines.append("        write_bytes(&mut buf, &mut off, word2.to_be_bytes());")
        for fname, ftype in fields:
            lines.append(f"        write_bytes(&mut buf, &mut off, self.{fname}.to_be_bytes());")
        lines.append("        buf")
        lines.append("    }")
        lines.append("")
        lines.append("    #[must_use]")
        lines.append("    pub fn decode(data: &[u8]) -> Option<Self> {")
        lines.append("        if data.len() != Self::ENCODED_SIZE {")
        lines.append("            return None;")
        lines.append("        }")
        lines.append("        let mut off = 0;")
        lines.append("        let word0 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));")
        lines.append("        let word1 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));")
        lines.append("        let word2 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));")
        lines.append("        let ver = (word0 >> 13) & 0x7;")
        lines.append("        let ptype = (word0 >> 12) & 0x1;")
        lines.append("        let sec_hdr = (word0 >> 11) & 0x1;")
        lines.append("        let apid = word0 & 0x7FF;")
        lines.append("        let seq_flags = (word1 >> 14) & 0x3;")
        lines.append("        if ver != CCSDS_VERSION")
        lines.append("            || ptype != Self::PACKET_TYPE")
        lines.append("            || sec_hdr != 0")
        lines.append("            || apid != Self::APID")
        lines.append("            || seq_flags != SEQ_FLAGS_STANDALONE")
        lines.append("            || word2 != Self::PAYLOAD_SIZE - 1")
        lines.append("        {")
        lines.append("            return None;")
        lines.append("        }")
        lines.append("        Some(Self {")
        for fname, ftype in fields:
            rsize = TYPES[ftype][0]
            rtype = TYPES[ftype][3]
            lines.append(
                f"            {fname}: {rtype}::from_be_bytes(read_bytes::<{rsize}>(data, &mut off)),"
            )
        lines.append("        })")
        lines.append("    }")
        lines.append("}")
        lines.append("")

    return "\n".join(lines)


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
    parser = argparse.ArgumentParser(description="Generate Python and Rust CCSDS packet codecs")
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

    py_src = generate_python(version, constants, packets)
    rs_src = generate_rust(version, constants, packets)

    if args.check:
        stale: list[str] = []
        if not PY_OUT.exists() or PY_OUT.read_text(encoding="utf-8") != py_src:
            stale.append(str(PY_OUT.relative_to(ROOT)))
        if not RS_OUT.exists() or RS_OUT.read_text(encoding="utf-8") != rs_src:
            stale.append(str(RS_OUT.relative_to(ROOT)))
        if stale:
            print(
                f"Generated protocol files are out of date ({', '.join(stale)}). "
                "Run `just gen-protocol`.",
                file=sys.stderr,
            )
            sys.exit(1)
        return

    PY_OUT.parent.mkdir(parents=True, exist_ok=True)
    RS_OUT.parent.mkdir(parents=True, exist_ok=True)

    PY_OUT.write_text(py_src, encoding="utf-8")
    RS_OUT.write_text(rs_src, encoding="utf-8")
    print(f"Generated {PY_OUT.relative_to(ROOT)} and {RS_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
