"""Code generator: reads protocol/packets.toml and emits Python + Rust codecs."""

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


def generate_rust(version: int, packets: dict[str, dict]) -> str:
    lines: list[str] = [
        "// AUTO-GENERATED from protocol/packets.toml — do not edit by hand.",
        "",
        f"pub const PROTOCOL_VERSION: u8 = {version};",
        f"pub const HEADER_SIZE: usize = {HEADER_SIZE};",
        "",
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
    ]

    for name, spec in packets.items():
        pkt_id = int(spec["id"])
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
        lines.append(f"    pub const PACKET_ID: u8 = {pkt_id};")
        lines.append(f"    pub const PAYLOAD_SIZE: u16 = {payload_size};")
        lines.append(
            "    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;"
        )
        lines.append("")
        lines.append("    #[must_use]")
        lines.append("    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {")
        lines.append("        let mut buf = [0u8; Self::ENCODED_SIZE];")
        lines.append("        let mut off = 0;")
        lines.append(
            "        write_bytes(&mut buf, &mut off, [PROTOCOL_VERSION, Self::PACKET_ID]);"
        )
        lines.append("        write_bytes(&mut buf, &mut off, Self::PAYLOAD_SIZE.to_be_bytes());")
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
        lines.append("        let [ver, id] = read_bytes::<2>(data, &mut off);")
        lines.append("        let len = u16::from_be_bytes(read_bytes::<2>(data, &mut off));")
        lines.append(
            "        if ver != PROTOCOL_VERSION || id != Self::PACKET_ID || len != Self::PAYLOAD_SIZE {"
        )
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
    parser = argparse.ArgumentParser(description="Generate Python and Rust packet codecs")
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
    rs_src = generate_rust(version, packets)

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
