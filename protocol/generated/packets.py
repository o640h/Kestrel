"""AUTO-GENERATED from protocol/packets.toml — do not edit by hand."""

import struct
from dataclasses import dataclass
from typing import ClassVar

CCSDS_VERSION: int = 0
HEADER_SIZE: int = 6
HEADER_STRUCT = struct.Struct(">HHH")
SEQ_FLAGS_STANDALONE: int = 3

SEV_INFO: int = 0
SEV_YELLOW: int = 1
SEV_RED: int = 2
EVENT_ECLIPSE_ENTER: int = 1
EVENT_ECLIPSE_EXIT: int = 2
EVENT_BAT_HEATER_ON: int = 3
EVENT_BAT_HEATER_OFF: int = 4
EVENT_TANK_HEATER_ON: int = 5
EVENT_TANK_HEATER_OFF: int = 6
EVENT_LIMIT_YELLOW: int = 10
EVENT_LIMIT_RED: int = 11
EVENT_LIMIT_CLEARED: int = 12
EVENT_FSW_STARTED: int = 20
EVENT_FSW_RESTORED: int = 21
EVENT_CMD_RECEIVED: int = 22
EVENT_CMD_REJECTED: int = 23
LIMIT_BAT_SOC_YELLOW: int = 1
LIMIT_BAT_SOC_RED: int = 2
LIMIT_BAT_TEMP_YELLOW: int = 4
LIMIT_BAT_TEMP_RED: int = 8
LIMIT_BUS_TEMP_YELLOW: int = 16
LIMIT_BUS_TEMP_RED: int = 32
LIMIT_TANK_TEMP_YELLOW: int = 64
LIMIT_TANK_TEMP_RED: int = 128
CMD_PING: int = 1
CMD_TIME_SYNC: int = 2
CMD_DUMP_STORED: int = 3
CMD_SET_HEATER: int = 4
CMD_CLEAR_RECORDER: int = 5
HEATER_TARGET_BATTERY: int = 0
HEATER_TARGET_TANK: int = 1
HEATER_MODE_AUTO: int = 0
HEATER_MODE_ON: int = 1
HEATER_MODE_OFF: int = 2
ACK_OK: int = 0
ACK_REJECTED: int = 1
ACK_UNKNOWN: int = 2
RECORDER_CAP: int = 512


@dataclass(frozen=True, slots=True)
class SensorTick:
    """world -> fsw: hardware sensor readings for one 1-second tick"""

    tick: int
    utc_s: float
    x_m: float
    y_m: float
    z_m: float
    vx_m_s: float
    vy_m_s: float
    vz_m_s: float
    lat_deg: float
    lon_deg: float
    alt_m: float
    speed_m_s: float
    sun_visible: int
    array_power_w: float
    battery_soc: float
    load_power_w: float
    shunted_power_w: float
    bus_temp_c: float
    battery_temp_c: float
    panel_temp_c: float
    tank_temp_c: float

    APID: ClassVar[int] = 1
    PACKET_ID: ClassVar[int] = 1
    PACKET_TYPE: ClassVar[int] = 1
    PAYLOAD_SIZE: ClassVar[int] = 161
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 161
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">QdddddddddddBdddddddd")

    def encode(self, seq: int = 0) -> bytes:
        word0 = ((CCSDS_VERSION & 0x7) << 13) | (self.PACKET_TYPE << 12) | (self.APID & 0x7FF)
        word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF)
        word2 = self.PAYLOAD_SIZE - 1
        header = HEADER_STRUCT.pack(word0, word1, word2)
        return header + self._STRUCT.pack(
            self.tick,
            self.utc_s,
            self.x_m,
            self.y_m,
            self.z_m,
            self.vx_m_s,
            self.vy_m_s,
            self.vz_m_s,
            self.lat_deg,
            self.lon_deg,
            self.alt_m,
            self.speed_m_s,
            self.sun_visible,
            self.array_power_w,
            self.battery_soc,
            self.load_power_w,
            self.shunted_power_w,
            self.bus_temp_c,
            self.battery_temp_c,
            self.panel_temp_c,
            self.tank_temp_c,
        )

    @classmethod
    def decode(cls, data: bytes) -> SensorTick:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        word0, word1, word2 = HEADER_STRUCT.unpack_from(data, 0)
        ver = (word0 >> 13) & 0x7
        ptype = (word0 >> 12) & 0x1
        sec_hdr = (word0 >> 11) & 0x1
        apid = word0 & 0x7FF
        seq_flags = (word1 >> 14) & 0x3
        if ver != CCSDS_VERSION:
            raise ValueError(f"CCSDS version mismatch: got {ver}, expected {CCSDS_VERSION}")
        if ptype != cls.PACKET_TYPE or sec_hdr != 0:
            raise ValueError(f"CCSDS header flags mismatch: type={ptype}, sec={sec_hdr}")
        if apid != cls.APID:
            raise ValueError(f"APID mismatch: got {apid}, expected {cls.APID}")
        if seq_flags != SEQ_FLAGS_STANDALONE:
            raise ValueError(f"unsupported sequence flags: {seq_flags}")
        if word2 != cls.PAYLOAD_SIZE - 1:
            raise ValueError(
                f"payload length mismatch: got {word2 + 1}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


@dataclass(frozen=True, slots=True)
class ActuatorCmd:
    """fsw -> world: actuator commands replying to SensorTick (lockstep)"""

    tick: int
    battery_heater_on: int
    tank_heater_on: int

    APID: ClassVar[int] = 2
    PACKET_ID: ClassVar[int] = 2
    PACKET_TYPE: ClassVar[int] = 0
    PAYLOAD_SIZE: ClassVar[int] = 10
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 10
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">QBB")

    def encode(self, seq: int = 0) -> bytes:
        word0 = ((CCSDS_VERSION & 0x7) << 13) | (self.PACKET_TYPE << 12) | (self.APID & 0x7FF)
        word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF)
        word2 = self.PAYLOAD_SIZE - 1
        header = HEADER_STRUCT.pack(word0, word1, word2)
        return header + self._STRUCT.pack(self.tick, self.battery_heater_on, self.tank_heater_on)

    @classmethod
    def decode(cls, data: bytes) -> ActuatorCmd:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        word0, word1, word2 = HEADER_STRUCT.unpack_from(data, 0)
        ver = (word0 >> 13) & 0x7
        ptype = (word0 >> 12) & 0x1
        sec_hdr = (word0 >> 11) & 0x1
        apid = word0 & 0x7FF
        seq_flags = (word1 >> 14) & 0x3
        if ver != CCSDS_VERSION:
            raise ValueError(f"CCSDS version mismatch: got {ver}, expected {CCSDS_VERSION}")
        if ptype != cls.PACKET_TYPE or sec_hdr != 0:
            raise ValueError(f"CCSDS header flags mismatch: type={ptype}, sec={sec_hdr}")
        if apid != cls.APID:
            raise ValueError(f"APID mismatch: got {apid}, expected {cls.APID}")
        if seq_flags != SEQ_FLAGS_STANDALONE:
            raise ValueError(f"unsupported sequence flags: {seq_flags}")
        if word2 != cls.PAYLOAD_SIZE - 1:
            raise ValueError(
                f"payload length mismatch: got {word2 + 1}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


@dataclass(frozen=True, slots=True)
class Housekeeping:
    """fsw -> ground: onboard housekeeping telemetry"""

    tick: int
    utc_s: float
    met_s: float
    x_m: float
    y_m: float
    z_m: float
    vx_m_s: float
    vy_m_s: float
    vz_m_s: float
    lat_deg: float
    lon_deg: float
    alt_m: float
    speed_m_s: float
    period_s: float
    orbit_num: int
    in_eclipse: int
    array_power_w: float
    battery_soc: float
    load_power_w: float
    shunted_power_w: float
    bus_temp_c: float
    battery_temp_c: float
    panel_temp_c: float
    tank_temp_c: float
    battery_heater_on: int
    tank_heater_on: int
    battery_heater_mode: int
    tank_heater_mode: int
    limit_flags: int
    event_count: int
    recorder_frames: int

    APID: ClassVar[int] = 3
    PACKET_ID: ClassVar[int] = 3
    PACKET_TYPE: ClassVar[int] = 0
    PAYLOAD_SIZE: ClassVar[int] = 192
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 192
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">QdddddddddddddIBddddddddBBBBIBH")

    def encode(self, seq: int = 0) -> bytes:
        word0 = ((CCSDS_VERSION & 0x7) << 13) | (self.PACKET_TYPE << 12) | (self.APID & 0x7FF)
        word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF)
        word2 = self.PAYLOAD_SIZE - 1
        header = HEADER_STRUCT.pack(word0, word1, word2)
        return header + self._STRUCT.pack(
            self.tick,
            self.utc_s,
            self.met_s,
            self.x_m,
            self.y_m,
            self.z_m,
            self.vx_m_s,
            self.vy_m_s,
            self.vz_m_s,
            self.lat_deg,
            self.lon_deg,
            self.alt_m,
            self.speed_m_s,
            self.period_s,
            self.orbit_num,
            self.in_eclipse,
            self.array_power_w,
            self.battery_soc,
            self.load_power_w,
            self.shunted_power_w,
            self.bus_temp_c,
            self.battery_temp_c,
            self.panel_temp_c,
            self.tank_temp_c,
            self.battery_heater_on,
            self.tank_heater_on,
            self.battery_heater_mode,
            self.tank_heater_mode,
            self.limit_flags,
            self.event_count,
            self.recorder_frames,
        )

    @classmethod
    def decode(cls, data: bytes) -> Housekeeping:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        word0, word1, word2 = HEADER_STRUCT.unpack_from(data, 0)
        ver = (word0 >> 13) & 0x7
        ptype = (word0 >> 12) & 0x1
        sec_hdr = (word0 >> 11) & 0x1
        apid = word0 & 0x7FF
        seq_flags = (word1 >> 14) & 0x3
        if ver != CCSDS_VERSION:
            raise ValueError(f"CCSDS version mismatch: got {ver}, expected {CCSDS_VERSION}")
        if ptype != cls.PACKET_TYPE or sec_hdr != 0:
            raise ValueError(f"CCSDS header flags mismatch: type={ptype}, sec={sec_hdr}")
        if apid != cls.APID:
            raise ValueError(f"APID mismatch: got {apid}, expected {cls.APID}")
        if seq_flags != SEQ_FLAGS_STANDALONE:
            raise ValueError(f"unsupported sequence flags: {seq_flags}")
        if word2 != cls.PAYLOAD_SIZE - 1:
            raise ValueError(
                f"payload length mismatch: got {word2 + 1}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


@dataclass(frozen=True, slots=True)
class Event:
    """fsw -> ground: onboard autonomous event (numeric ID + value, zero strings)"""

    tick: int
    utc_s: float
    event_id: int
    severity: int
    limit: int
    value: float

    APID: ClassVar[int] = 4
    PACKET_ID: ClassVar[int] = 4
    PACKET_TYPE: ClassVar[int] = 0
    PAYLOAD_SIZE: ClassVar[int] = 31
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 31
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">QdHBId")

    def encode(self, seq: int = 0) -> bytes:
        word0 = ((CCSDS_VERSION & 0x7) << 13) | (self.PACKET_TYPE << 12) | (self.APID & 0x7FF)
        word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF)
        word2 = self.PAYLOAD_SIZE - 1
        header = HEADER_STRUCT.pack(word0, word1, word2)
        return header + self._STRUCT.pack(
            self.tick,
            self.utc_s,
            self.event_id,
            self.severity,
            self.limit,
            self.value,
        )

    @classmethod
    def decode(cls, data: bytes) -> Event:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        word0, word1, word2 = HEADER_STRUCT.unpack_from(data, 0)
        ver = (word0 >> 13) & 0x7
        ptype = (word0 >> 12) & 0x1
        sec_hdr = (word0 >> 11) & 0x1
        apid = word0 & 0x7FF
        seq_flags = (word1 >> 14) & 0x3
        if ver != CCSDS_VERSION:
            raise ValueError(f"CCSDS version mismatch: got {ver}, expected {CCSDS_VERSION}")
        if ptype != cls.PACKET_TYPE or sec_hdr != 0:
            raise ValueError(f"CCSDS header flags mismatch: type={ptype}, sec={sec_hdr}")
        if apid != cls.APID:
            raise ValueError(f"APID mismatch: got {apid}, expected {cls.APID}")
        if seq_flags != SEQ_FLAGS_STANDALONE:
            raise ValueError(f"unsupported sequence flags: {seq_flags}")
        if word2 != cls.PAYLOAD_SIZE - 1:
            raise ValueError(
                f"payload length mismatch: got {word2 + 1}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


@dataclass(frozen=True, slots=True)
class Command:
    """ground -> fsw: telecommand uplink"""

    seq_id: int
    cmd_id: int
    arg_u64: int
    arg_f64: float

    APID: ClassVar[int] = 5
    PACKET_ID: ClassVar[int] = 5
    PACKET_TYPE: ClassVar[int] = 1
    PAYLOAD_SIZE: ClassVar[int] = 22
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 22
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">IHQd")

    def encode(self, seq: int = 0) -> bytes:
        word0 = ((CCSDS_VERSION & 0x7) << 13) | (self.PACKET_TYPE << 12) | (self.APID & 0x7FF)
        word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF)
        word2 = self.PAYLOAD_SIZE - 1
        header = HEADER_STRUCT.pack(word0, word1, word2)
        return header + self._STRUCT.pack(self.seq_id, self.cmd_id, self.arg_u64, self.arg_f64)

    @classmethod
    def decode(cls, data: bytes) -> Command:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        word0, word1, word2 = HEADER_STRUCT.unpack_from(data, 0)
        ver = (word0 >> 13) & 0x7
        ptype = (word0 >> 12) & 0x1
        sec_hdr = (word0 >> 11) & 0x1
        apid = word0 & 0x7FF
        seq_flags = (word1 >> 14) & 0x3
        if ver != CCSDS_VERSION:
            raise ValueError(f"CCSDS version mismatch: got {ver}, expected {CCSDS_VERSION}")
        if ptype != cls.PACKET_TYPE or sec_hdr != 0:
            raise ValueError(f"CCSDS header flags mismatch: type={ptype}, sec={sec_hdr}")
        if apid != cls.APID:
            raise ValueError(f"APID mismatch: got {apid}, expected {cls.APID}")
        if seq_flags != SEQ_FLAGS_STANDALONE:
            raise ValueError(f"unsupported sequence flags: {seq_flags}")
        if word2 != cls.PAYLOAD_SIZE - 1:
            raise ValueError(
                f"payload length mismatch: got {word2 + 1}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


@dataclass(frozen=True, slots=True)
class CommandAck:
    """fsw -> ground: acknowledgement for a received telecommand"""

    seq_id: int
    cmd_id: int
    status: int
    value: float

    APID: ClassVar[int] = 6
    PACKET_ID: ClassVar[int] = 6
    PACKET_TYPE: ClassVar[int] = 0
    PAYLOAD_SIZE: ClassVar[int] = 15
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 15
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">IHBd")

    def encode(self, seq: int = 0) -> bytes:
        word0 = ((CCSDS_VERSION & 0x7) << 13) | (self.PACKET_TYPE << 12) | (self.APID & 0x7FF)
        word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF)
        word2 = self.PAYLOAD_SIZE - 1
        header = HEADER_STRUCT.pack(word0, word1, word2)
        return header + self._STRUCT.pack(self.seq_id, self.cmd_id, self.status, self.value)

    @classmethod
    def decode(cls, data: bytes) -> CommandAck:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        word0, word1, word2 = HEADER_STRUCT.unpack_from(data, 0)
        ver = (word0 >> 13) & 0x7
        ptype = (word0 >> 12) & 0x1
        sec_hdr = (word0 >> 11) & 0x1
        apid = word0 & 0x7FF
        seq_flags = (word1 >> 14) & 0x3
        if ver != CCSDS_VERSION:
            raise ValueError(f"CCSDS version mismatch: got {ver}, expected {CCSDS_VERSION}")
        if ptype != cls.PACKET_TYPE or sec_hdr != 0:
            raise ValueError(f"CCSDS header flags mismatch: type={ptype}, sec={sec_hdr}")
        if apid != cls.APID:
            raise ValueError(f"APID mismatch: got {apid}, expected {cls.APID}")
        if seq_flags != SEQ_FLAGS_STANDALONE:
            raise ValueError(f"unsupported sequence flags: {seq_flags}")
        if word2 != cls.PAYLOAD_SIZE - 1:
            raise ValueError(
                f"payload length mismatch: got {word2 + 1}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


type Packet = SensorTick | ActuatorCmd | Housekeeping | Event | Command | CommandAck

_BY_APID: dict[int, type[Packet]] = {
    SensorTick.APID: SensorTick,
    ActuatorCmd.APID: ActuatorCmd,
    Housekeeping.APID: Housekeeping,
    Event.APID: Event,
    Command.APID: Command,
    CommandAck.APID: CommandAck,
}


def decode_seq(data: bytes) -> int:
    """Extract the 14-bit CCSDS packet sequence count from the 6-byte primary header."""
    if len(data) < HEADER_SIZE:
        raise ValueError(f"packet shorter than {HEADER_SIZE}-byte header")
    _, word1, _ = HEADER_STRUCT.unpack_from(data, 0)
    return word1 & 0x3FFF


def decode_any(data: bytes) -> Packet:
    """Decode any known Kestrel CCSDS packet by inspecting its 6-byte header."""
    if len(data) < HEADER_SIZE:
        raise ValueError(f"packet shorter than {HEADER_SIZE}-byte header")
    word0, _, _ = HEADER_STRUCT.unpack_from(data, 0)
    apid = word0 & 0x7FF
    cls = _BY_APID.get(apid)
    if cls is None:
        raise ValueError(f"unknown APID: {apid}")
    return cls.decode(data)
