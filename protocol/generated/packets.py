"""AUTO-GENERATED from protocol/packets.toml — do not edit by hand."""

import struct
from dataclasses import dataclass
from typing import ClassVar

PROTOCOL_VERSION: int = 1
HEADER_SIZE: int = 4
HEADER_STRUCT = struct.Struct(">BBH")


@dataclass(frozen=True, slots=True)
class SensorTick:
    """world -> fsw: hardware sensor readings for one 1-second tick"""

    tick: int
    utc_s: float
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

    PACKET_ID: ClassVar[int] = 1
    PAYLOAD_SIZE: ClassVar[int] = 113
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 113
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">QdddddBdddddddd")

    def encode(self) -> bytes:
        header = HEADER_STRUCT.pack(PROTOCOL_VERSION, self.PACKET_ID, self.PAYLOAD_SIZE)
        return header + self._STRUCT.pack(
            self.tick,
            self.utc_s,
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
        ver, pkt_id, payload_len = HEADER_STRUCT.unpack_from(data, 0)
        if ver != PROTOCOL_VERSION:
            raise ValueError(f"version mismatch: got {ver}, expected {PROTOCOL_VERSION}")
        if pkt_id != cls.PACKET_ID:
            raise ValueError(f"packet id mismatch: got {pkt_id}, expected {cls.PACKET_ID}")
        if payload_len != cls.PAYLOAD_SIZE:
            raise ValueError(
                f"payload length mismatch: got {payload_len}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


@dataclass(frozen=True, slots=True)
class ActuatorCmd:
    """fsw -> world: actuator commands replying to SensorTick (lockstep)"""

    tick: int
    battery_heater_on: int
    tank_heater_on: int

    PACKET_ID: ClassVar[int] = 2
    PAYLOAD_SIZE: ClassVar[int] = 10
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 10
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">QBB")

    def encode(self) -> bytes:
        header = HEADER_STRUCT.pack(PROTOCOL_VERSION, self.PACKET_ID, self.PAYLOAD_SIZE)
        return header + self._STRUCT.pack(self.tick, self.battery_heater_on, self.tank_heater_on)

    @classmethod
    def decode(cls, data: bytes) -> ActuatorCmd:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        ver, pkt_id, payload_len = HEADER_STRUCT.unpack_from(data, 0)
        if ver != PROTOCOL_VERSION:
            raise ValueError(f"version mismatch: got {ver}, expected {PROTOCOL_VERSION}")
        if pkt_id != cls.PACKET_ID:
            raise ValueError(f"packet id mismatch: got {pkt_id}, expected {cls.PACKET_ID}")
        if payload_len != cls.PAYLOAD_SIZE:
            raise ValueError(
                f"payload length mismatch: got {payload_len}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


@dataclass(frozen=True, slots=True)
class Housekeeping:
    """fsw -> ground (via world): onboard housekeeping telemetry"""

    tick: int
    utc_s: float
    met_s: float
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
    limit_flags: int

    PACKET_ID: ClassVar[int] = 3
    PAYLOAD_SIZE: ClassVar[int] = 139
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 139
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">QdddddddIBddddddddBBI")

    def encode(self) -> bytes:
        header = HEADER_STRUCT.pack(PROTOCOL_VERSION, self.PACKET_ID, self.PAYLOAD_SIZE)
        return header + self._STRUCT.pack(
            self.tick,
            self.utc_s,
            self.met_s,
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
            self.limit_flags,
        )

    @classmethod
    def decode(cls, data: bytes) -> Housekeeping:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        ver, pkt_id, payload_len = HEADER_STRUCT.unpack_from(data, 0)
        if ver != PROTOCOL_VERSION:
            raise ValueError(f"version mismatch: got {ver}, expected {PROTOCOL_VERSION}")
        if pkt_id != cls.PACKET_ID:
            raise ValueError(f"packet id mismatch: got {pkt_id}, expected {cls.PACKET_ID}")
        if payload_len != cls.PAYLOAD_SIZE:
            raise ValueError(
                f"payload length mismatch: got {payload_len}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


@dataclass(frozen=True, slots=True)
class Event:
    """fsw -> ground (via world): onboard autonomous event (numeric ID + value, zero strings)"""

    tick: int
    utc_s: float
    event_id: int
    severity: int
    value: float

    PACKET_ID: ClassVar[int] = 4
    PAYLOAD_SIZE: ClassVar[int] = 27
    ENCODED_SIZE: ClassVar[int] = HEADER_SIZE + 27
    _STRUCT: ClassVar[struct.Struct] = struct.Struct(">QdHBd")

    def encode(self) -> bytes:
        header = HEADER_STRUCT.pack(PROTOCOL_VERSION, self.PACKET_ID, self.PAYLOAD_SIZE)
        return header + self._STRUCT.pack(
            self.tick,
            self.utc_s,
            self.event_id,
            self.severity,
            self.value,
        )

    @classmethod
    def decode(cls, data: bytes) -> Event:
        if len(data) != cls.ENCODED_SIZE:
            raise ValueError(f"expected {cls.ENCODED_SIZE} bytes, got {len(data)}")
        ver, pkt_id, payload_len = HEADER_STRUCT.unpack_from(data, 0)
        if ver != PROTOCOL_VERSION:
            raise ValueError(f"version mismatch: got {ver}, expected {PROTOCOL_VERSION}")
        if pkt_id != cls.PACKET_ID:
            raise ValueError(f"packet id mismatch: got {pkt_id}, expected {cls.PACKET_ID}")
        if payload_len != cls.PAYLOAD_SIZE:
            raise ValueError(
                f"payload length mismatch: got {payload_len}, expected {cls.PAYLOAD_SIZE}"
            )
        return cls(*cls._STRUCT.unpack_from(data, HEADER_SIZE))


type Packet = SensorTick | ActuatorCmd | Housekeeping | Event

_BY_ID: dict[int, type[Packet]] = {
    SensorTick.PACKET_ID: SensorTick,
    ActuatorCmd.PACKET_ID: ActuatorCmd,
    Housekeeping.PACKET_ID: Housekeeping,
    Event.PACKET_ID: Event,
}


def decode_any(data: bytes) -> Packet:
    """Decode any known Kestrel packet by inspecting its 4-byte header."""
    if len(data) < HEADER_SIZE:
        raise ValueError(f"packet shorter than {HEADER_SIZE}-byte header")
    _, pkt_id, _ = HEADER_STRUCT.unpack_from(data, 0)
    cls = _BY_ID.get(pkt_id)
    if cls is None:
        raise ValueError(f"unknown packet id: {pkt_id}")
    return cls.decode(data)
