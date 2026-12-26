"""Phase 1 Textual dashboard for Kestrel: quiet columns and braille ground track."""

import argparse
import tomllib
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Static

from ground.link import GroundLink, RunMode
from ground.map import map_size, render_ground_track
from protocol.generated.packets import (
    EVENT_BAT_HEATER_OFF,
    EVENT_BAT_HEATER_ON,
    EVENT_ECLIPSE_ENTER,
    EVENT_ECLIPSE_EXIT,
    EVENT_LIMIT_CLEARED,
    EVENT_LIMIT_RED,
    EVENT_LIMIT_YELLOW,
    EVENT_TANK_HEATER_OFF,
    EVENT_TANK_HEATER_ON,
    LIMIT_BAT_SOC_RED,
    LIMIT_BAT_SOC_YELLOW,
    LIMIT_BAT_TEMP_RED,
    LIMIT_BAT_TEMP_YELLOW,
    LIMIT_BUS_TEMP_RED,
    LIMIT_BUS_TEMP_YELLOW,
    LIMIT_TANK_TEMP_RED,
    LIMIT_TANK_TEMP_YELLOW,
    Event,
    Housekeeping,
)
from world.orbit import State

DEFAULT_MISSION = Path("missions/sso.toml")
POLL_HZ = 20.0
DISPLAY_HZ = 4.0

_LABEL = "#9fb0c9"
_VALUE = "#f1f5f9"
_ACCENT = "#f6c177"
_AMBER = "#eb6f92"
_DIM = "#8394ad"

_LIMIT_NAMES: tuple[tuple[int, str], ...] = (
    (LIMIT_BAT_SOC_RED, "battery soc red"),
    (LIMIT_BAT_SOC_YELLOW, "battery soc yellow"),
    (LIMIT_BAT_TEMP_RED, "battery temp red"),
    (LIMIT_BAT_TEMP_YELLOW, "battery temp yellow"),
    (LIMIT_BUS_TEMP_RED, "bus temp red"),
    (LIMIT_BUS_TEMP_YELLOW, "bus temp yellow"),
    (LIMIT_TANK_TEMP_RED, "tank temp red"),
    (LIMIT_TANK_TEMP_YELLOW, "tank temp yellow"),
)


def _limit_style(flags: int, yellow_bit: int, red_bit: int) -> str:
    if flags & red_bit:
        return _AMBER
    if flags & yellow_bit:
        return _ACCENT
    return _VALUE


def _describe_event(ev: Event) -> str:
    """Format a numeric onboard Event packet into a concise human-readable line."""
    if ev.event_id == EVENT_ECLIPSE_ENTER:
        return f"eclipse entry, battery {ev.value * 100.0:.1f} %"
    if ev.event_id == EVENT_ECLIPSE_EXIT:
        return f"eclipse exit, battery {ev.value * 100.0:.1f} %"
    if ev.event_id == EVENT_BAT_HEATER_ON:
        return f"battery heater on at {ev.value:.1f} °C"
    if ev.event_id == EVENT_BAT_HEATER_OFF:
        return f"battery heater off at {ev.value:.1f} °C"
    if ev.event_id == EVENT_TANK_HEATER_ON:
        return f"tank heater on at {ev.value:.1f} °C"
    if ev.event_id == EVENT_TANK_HEATER_OFF:
        return f"tank heater off at {ev.value:.1f} °C"
    bits = int(ev.value)
    names = [name for bit, name in _LIMIT_NAMES if bits & bit]
    label = ", ".join(names) if names else f"0x{bits:02x}"
    if ev.event_id == EVENT_LIMIT_YELLOW:
        return f"limit warning: {label}"
    if ev.event_id == EVENT_LIMIT_RED:
        return f"limit alarm: {label}"
    if ev.event_id == EVENT_LIMIT_CLEARED:
        return f"limit cleared: {label}"
    return f"event #{ev.event_id} ({ev.value:.2f})"


def _format_events(events: Sequence[Event], width: int, max_lines: int = 3) -> tuple[Text, int]:
    """Render the most recent onboard events centred beneath the telemetry block."""
    recent = list(events)[-max_lines:]
    if not recent:
        return Text(""), 0

    rendered: list[Text] = []
    for ev in reversed(recent):
        ts = datetime.fromtimestamp(ev.utc_s, tz=UTC).strftime("%H:%M:%S")
        msg_style = _AMBER if ev.severity == 2 else (_ACCENT if ev.severity == 1 else _LABEL)
        line = Text()
        line.append(ts, style=_DIM)
        line.append("   ")
        line.append(_describe_event(ev), style=msg_style)
        rendered.append(line)

    block_w = max(len(line.plain) for line in rendered)
    left_pad = max(0, (width - block_w) // 2)
    out = Text()
    for i, line in enumerate(rendered):
        if i > 0:
            out.append("\n")
        out.append(" " * left_pad)
        out.append_text(line)
    return out, len(rendered)


def _format_met(seconds: float) -> str:
    """Format Mission Elapsed Time as '<days>d HH:MM:SS'."""
    total = max(0, int(seconds))
    days, rem = divmod(total, 86_400)
    hours, rem = divmod(rem, 3_600)
    mins, secs = divmod(rem, 60)
    return f"{days}d {hours:02d}:{mins:02d}:{secs:02d}"


def _format_header(
    name: str,
    mode: RunMode,
    warp: int,
    hk: Housekeeping,
    width: int,
    contact_station: str | None = None,
    stale_s: float | None = None,
) -> Text:
    """Single calm header line: name, mode, sunlit/eclipse, contact on left; UTC on right."""
    left = Text()
    left.append(name, style=f"bold {_VALUE}")
    left.append("   ")

    mode_label = "live" if mode == "live" else f"scenario {warp}x"
    left.append(mode_label, style=_ACCENT)
    left.append(" · ", style=_DIM)

    if hk.in_eclipse:
        left.append("eclipse", style=_AMBER)
    else:
        left.append("sunlit", style="#dbe4f0")

    left.append(" · ", style=_DIM)
    if contact_station is not None:
        left.append(contact_station.lower(), style=_ACCENT)
    elif stale_s is not None and stale_s >= 3.0:
        left.append(f"stale {int(stale_s)}s", style=_AMBER)
    else:
        left.append("no contact", style=_DIM)

    utc = datetime.fromtimestamp(hk.utc_s, tz=UTC)
    right_str = utc.strftime("%Y-%m-%d  %H:%M:%S UTC")
    pad = max(2, width - len(left.plain) - len(right_str))
    left.append(" " * pad)
    left.append(right_str, style=_LABEL)
    return left


def _format_cell(label: str, value: str, unit: str, label_w: int, val_style: str) -> Text:
    cell = Text()
    cell.append(f"{label:<{label_w}}", style=_LABEL)
    cell.append(value, style=val_style)
    if unit:
        cell.append(f" {unit}", style=_DIM)
    return cell


def _join_row(cells: tuple[Text, ...], gap: str) -> Text:
    row = Text()
    for i, cell in enumerate(cells):
        if i > 0:
            row.append(gap)
        row.append_text(cell)
    return row


def _format_orbit_block(hk: Housekeeping) -> tuple[list[Text], int]:
    """Original 2x4 orbital telemetry block."""
    alt_km = hk.alt_m / 1_000.0
    period_min = hk.period_s / 60.0
    speed_km_s = hk.speed_m_s / 1_000.0
    lat_hem = "N" if hk.lat_deg >= 0 else "S"
    lon_hem = "E" if hk.lon_deg >= 0 else "W"
    in_eclipse = bool(hk.in_eclipse)
    sun_style = _AMBER if in_eclipse else _VALUE
    gap = "   "

    row1 = _join_row(
        (
            _format_cell("latitude", f"{abs(hk.lat_deg):6.2f}°", lat_hem, 11, _VALUE),
            _format_cell("altitude", f"{alt_km:6.1f}", "km ", 10, _VALUE),
            _format_cell("speed", f"{speed_km_s:5.2f}", "km/s", 7, _VALUE),
            _format_cell("met", f"{_format_met(hk.met_s):<12}", "", 5, _VALUE),
        ),
        gap,
    )
    row2 = _join_row(
        (
            _format_cell("longitude", f"{abs(hk.lon_deg):6.2f}°", lon_hem, 11, _VALUE),
            _format_cell("period", f"{period_min:6.2f}", "min", 10, _VALUE),
            _format_cell("orbit", f"{hk.orbit_num:>5}", "    ", 7, _VALUE),
            _format_cell("sun", f"{'eclipse' if in_eclipse else 'sunlit':<12}", "", 5, sun_style),
        ),
        gap,
    )
    block_w = max(len(row1.plain), len(row2.plain))
    return [row1, row2], block_w


def _format_power_block(hk: Housekeeping) -> tuple[list[Text], int]:
    """2x2 electrical power telemetry block."""
    soc_pct = hk.battery_soc * 100.0
    bat_style = _limit_style(hk.limit_flags, LIMIT_BAT_SOC_YELLOW, LIMIT_BAT_SOC_RED)
    net_w = hk.array_power_w - hk.load_power_w - hk.shunted_power_w
    if net_w > 0.5:
        net_val = f"+{net_w:.0f}"
        net_style = _ACCENT
    elif net_w < -0.5:
        net_val = f"{net_w:.0f}"
        net_style = _AMBER
    else:
        net_val = "0"
        net_style = _VALUE
    gap = "   "

    row1 = _join_row(
        (
            _format_cell("battery", f"{soc_pct:5.1f}", "%", 9, bat_style),
            _format_cell("load", f"{hk.load_power_w:5.0f}", "W", 6, _VALUE),
        ),
        gap,
    )
    row2 = _join_row(
        (
            _format_cell("arrays", f"{hk.array_power_w:5.0f}", "W", 9, _VALUE),
            _format_cell("net", f"{net_val:>5}", "W", 6, net_style),
        ),
        gap,
    )
    block_w = max(len(row1.plain), len(row2.plain))
    return [row1, row2], block_w


def _format_thermal_block(hk: Housekeeping) -> tuple[list[Text], int]:
    """2x2 thermal telemetry block (bus, battery, panels, tank in deg C + heater state)."""
    bus_style = _limit_style(hk.limit_flags, LIMIT_BUS_TEMP_YELLOW, LIMIT_BUS_TEMP_RED)
    bat_style = _limit_style(hk.limit_flags, LIMIT_BAT_TEMP_YELLOW, LIMIT_BAT_TEMP_RED)
    tank_style = _limit_style(hk.limit_flags, LIMIT_TANK_TEMP_YELLOW, LIMIT_TANK_TEMP_RED)
    gap = "   "

    bat_cell = _format_cell("battery", f"{hk.battery_temp_c:5.1f}", "°C", 9, bat_style)
    if hk.battery_heater_on:
        bat_cell.append(" htr", style=_ACCENT)
    else:
        bat_cell.append("    ")

    bus_cell = _format_cell("bus", f"{hk.bus_temp_c:5.1f}", "°C", 9, bus_style)
    bus_cell.append("    ")

    tank_cell = _format_cell("tank", f"{hk.tank_temp_c:5.1f}", "°C", 8, tank_style)
    if hk.tank_heater_on:
        tank_cell.append(" htr", style=_ACCENT)

    row1 = _join_row(
        (bus_cell, _format_cell("panels", f"{hk.panel_temp_c:5.1f}", "°C", 8, _VALUE)),
        gap,
    )
    row2 = _join_row((bat_cell, tank_cell), gap)
    block_w = max(len(row1.plain), len(row2.plain))
    return [row1, row2], block_w


def _merge_side_by_side(
    blocks: list[tuple[list[Text], int]], divider: str
) -> tuple[list[Text], int]:
    """Join equal-height blocks horizontally with a subtle vertical divider."""
    rows = len(blocks[0][0])
    merged: list[Text] = []
    for r in range(rows):
        line = Text()
        for idx, (lines, _) in enumerate(blocks):
            if idx > 0:
                line.append(divider, style="#3b4659")
            line.append_text(lines[r])
        merged.append(line)
    total_w = sum(w for _, w in blocks) + (len(blocks) - 1) * len(divider)
    return merged, total_w


def _format_telemetry(
    hk: Housekeeping, layout_width: int, center_width: int | None = None
) -> tuple[Text, int]:
    """Subsystem telemetry groups driven by fsw Housekeeping, centred beneath the map.

    Uses layout_width to decide side-by-side vs stacked, and center_width (defaults
    to layout_width) for horizontal centring so reserved and rendered row counts match.
    """
    orbit = _format_orbit_block(hk)
    power = _format_power_block(hk)
    thermal = _format_thermal_block(hk)
    divider = "   │   "
    pad_w = layout_width if center_width is None else center_width

    all_w = orbit[1] + power[1] + thermal[1] + 2 * len(divider)
    bus_w = power[1] + thermal[1] + len(divider)

    if all_w <= layout_width:
        bands = [_merge_side_by_side([orbit, power, thermal], divider)]
    elif bus_w <= layout_width:
        bands = [orbit, _merge_side_by_side([power, thermal], divider)]
    else:
        bands = [orbit, power, thermal]

    out = Text()
    line_count = 0
    for b_idx, (lines, band_w) in enumerate(bands):
        if b_idx > 0:
            out.append("\n\n")
            line_count += 1
        left_pad = max(0, (pad_w - band_w) // 2)
        for r_idx, line in enumerate(lines):
            if r_idx > 0:
                out.append("\n")
            out.append(" " * left_pad)
            out.append_text(line)
            line_count += 1
    return out, line_count


class KestrelApp(App[None]):
    """Quiet-columns terminal console for Kestrel (Phase 1: First Light)."""

    CSS = """
    Screen {
        background: ansi_default;
        padding: 1 2;
        overflow: hidden;
    }
    Static {
        background: ansi_default;
    }
    #header {
        height: 1;
        margin-bottom: 1;
    }
    #map {
        height: auto;
        margin-bottom: 1;
    }
    #telemetry {
        height: auto;
        margin-top: 1;
    }
    #events {
        height: 3;
        margin-top: 1;
    }
    #spacer {
        height: 1fr;
    }
    #keys {
        height: 1;
        margin-top: 1;
        color: #8394ad;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("q", "quit", "Quit"),
        Binding("1", "set_warp(1)", "1x"),
        Binding("2", "set_warp(10)", "10x"),
        Binding("3", "set_warp(100)", "100x"),
        Binding("4", "set_warp(1000)", "1000x"),
        Binding("m", "toggle_mode", "Mode"),
    ]

    def __init__(
        self,
        mission_path: Path = DEFAULT_MISSION,
        mode: RunMode = "live",
        warp: int = 1,
        world_port: int | None = None,
    ) -> None:
        super().__init__(ansi_color=True)
        with mission_path.open("rb") as f:
            self.mission_name = str(tomllib.load(f)["name"])
        self.mode: RunMode = mode
        self.warp = 1 if mode == "live" else warp
        self._link = GroundLink(
            mission_path=mission_path,
            mode=mode,
            warp=self.warp,
            world_port=world_port,
        )
        self._dirty = False
        self._shown_map: Text | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield Static(id="map")
        yield Static(id="telemetry")
        yield Static(id="events")
        yield Static(id="spacer")
        yield Static(id="keys")

    def on_mount(self) -> None:
        self._link.poll()
        self._refresh_view()
        self.set_interval(1.0 / POLL_HZ, self._on_poll)
        self.set_interval(1.0 / DISPLAY_HZ, self._on_display)

    def on_unmount(self) -> None:
        self._link.close()

    def on_resize(self) -> None:
        self._refresh_view()

    def action_set_warp(self, warp: int) -> None:
        if self._link.mode == "live":
            return
        self.warp = warp
        self._link.set_warp(warp)
        self._refresh_view()

    def action_toggle_mode(self) -> None:
        self.mode = "scenario" if self._link.mode == "live" else "live"
        self.warp = 1 if self.mode == "live" else 100
        self._link.set_mode(self.mode)
        self._refresh_view()

    def _on_poll(self) -> None:
        if self._link.poll():
            self._dirty = True
            self.mode = self._link.mode
            self.warp = self._link.warp

    def _on_display(self) -> None:
        stale_s = self._link.stale_seconds()
        if self._dirty or (stale_s is not None and stale_s >= 3.0):
            self._dirty = False
            self._refresh_view()

    def _refresh_view(self) -> None:
        hk = self._link.last_hk
        if hk is None:
            waiting = Text()
            waiting.append(self.mission_name, style=f"bold {_VALUE}")
            waiting.append("   waiting for world...", style=_DIM)
            self.query_one("#header", Static).update(waiting)
            return
        width = max(60, self.size.width - 4)

        telemetry, telem_rows = _format_telemetry(hk, width)

        # Chrome outside the map: padding(2) + header(2) + map margin(1) + telem margin(1)
        # + events(4: margin + 3 fixed lines) + keys(2) = 12 + telem_rows
        map_cols, map_rows = map_size(width, max(4, self.size.height - (12 + telem_rows)))

        self.query_one("#header", Static).update(
            _format_header(
                self.mission_name,
                self._link.mode,
                self._link.warp,
                hk,
                map_cols,
                contact_station=self._link.contact_station,
                stale_s=self._link.stale_seconds(),
            )
        )
        telemetry, _ = _format_telemetry(hk, width, center_width=map_cols)
        self.query_one("#telemetry", Static).update(telemetry)
        events_text, _ = _format_events(self._link.events, map_cols)
        self.query_one("#events", Static).update(events_text)

        # Drive the map strictly from fsw Housekeeping (never peeking at world's sim.state)
        hk_state = State(hk.x_m, hk.y_m, hk.z_m, hk.vx_m_s, hk.vy_m_s, hk.vz_m_s)
        hk_utc = datetime.fromtimestamp(hk.utc_s, tz=UTC)
        world_map = render_ground_track(
            hk_state,
            hk_utc,
            hk.lat_deg,
            hk.lon_deg,
            hk.period_s,
            cols=map_cols,
            rows=map_rows,
        )
        if world_map != self._shown_map:
            self.query_one("#map", Static).update(world_map)
            self._shown_map = world_map

        if self.mode == "live":
            keys = "m  scenario    q  quit"
        else:
            keys = "1-4  warp (1x/10x/100x/1000x)    m  live    q  quit"
        self.query_one("#keys", Static).update(keys)


def main() -> None:
    parser = argparse.ArgumentParser(description="Kestrel ground console")
    parser.add_argument(
        "--mode",
        choices=("live", "scenario"),
        default="live",
        help="Run in LIVE (real UTC) or SCENARIO (time warp) mode",
    )
    parser.add_argument(
        "--warp",
        type=int,
        default=100,
        help="Initial time warp multiplier in SCENARIO mode (default: 100)",
    )
    parser.add_argument(
        "--mission",
        type=Path,
        default=DEFAULT_MISSION,
        help="Path to mission TOML file",
    )
    parser.add_argument(
        "--world-port",
        type=int,
        default=None,
        help="Connect to an already-running world process on this UDP port",
    )
    args = parser.parse_args()

    app = KestrelApp(
        mission_path=args.mission,
        mode=args.mode,
        warp=args.warp,
        world_port=args.world_port,
    )
    app.run()


if __name__ == "__main__":
    main()
