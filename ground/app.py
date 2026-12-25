"""Phase 1 Textual dashboard for Kestrel: quiet columns and braille ground track."""

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Static

from ground.map import map_size, render_ground_track
from protocol.generated.packets import Housekeeping
from world.link import FswLink
from world.sim import MissionConfig, RunMode, Simulation

DEFAULT_MISSION = Path("missions/sso.toml")
DISPLAY_HZ = 4.0

_LABEL = "#9fb0c9"
_VALUE = "#f1f5f9"
_ACCENT = "#f6c177"
_AMBER = "#eb6f92"
_DIM = "#8394ad"


def _format_met(seconds: float) -> str:
    """Format Mission Elapsed Time as '<days>d HH:MM:SS'."""
    total = max(0, int(seconds))
    days, rem = divmod(total, 86_400)
    hours, rem = divmod(rem, 3_600)
    mins, secs = divmod(rem, 60)
    return f"{days}d {hours:02d}:{mins:02d}:{secs:02d}"


def _format_header(name: str, mode: RunMode, warp: int, hk: Housekeeping, width: int) -> Text:
    """Single calm header line: name, mode, sunlit/eclipse on left; UTC on right."""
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
    bat_style = _AMBER if hk.battery_soc < 0.30 else _VALUE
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
    """2x2 thermal telemetry block (bus, battery, panels, tank in deg C)."""
    bat_style = _AMBER if hk.battery_temp_c < 5.0 else _VALUE
    tank_style = _AMBER if hk.tank_temp_c < -5.0 else _VALUE
    gap = "   "

    row1 = _join_row(
        (
            _format_cell("bus", f"{hk.bus_temp_c:5.1f}", "°C", 9, _VALUE),
            _format_cell("panels", f"{hk.panel_temp_c:5.1f}", "°C", 8, _VALUE),
        ),
        gap,
    )
    row2 = _join_row(
        (
            _format_cell("battery", f"{hk.battery_temp_c:5.1f}", "°C", 9, bat_style),
            _format_cell("tank", f"{hk.tank_temp_c:5.1f}", "°C", 8, tank_style),
        ),
        gap,
    )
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
        config: MissionConfig,
        mode: RunMode = "live",
        warp: int = 1,
    ) -> None:
        super().__init__(ansi_color=True)
        self.config = config
        self.mode: RunMode = mode
        self.warp = 1 if mode == "live" else warp
        self.sim = Simulation(config, mode=mode)
        self._fsw = self._start_fsw(self.sim.start_orbit)
        self.sim.attach_fsw(self._fsw)
        self._step_accum = 0.0
        self._shown_map: Text | None = None

    def _start_fsw(self, start_orbit: int) -> FswLink:
        return FswLink(
            epoch_s=self.config.insertion_epoch.timestamp(),
            start_orbit=start_orbit,
        )

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield Static(id="map")
        yield Static(id="telemetry")
        yield Static(id="spacer")
        yield Static(id="keys")

    def on_mount(self) -> None:
        self._refresh_view()
        self.set_interval(1.0 / DISPLAY_HZ, self._on_tick)

    def on_unmount(self) -> None:
        self._fsw.close()

    def on_resize(self) -> None:
        self._refresh_view()

    def action_set_warp(self, warp: int) -> None:
        if self.mode == "live":
            return
        self.warp = warp
        self._refresh_view()

    def action_toggle_mode(self) -> None:
        self.mode = "scenario" if self.mode == "live" else "live"
        self.warp = 1 if self.mode == "live" else 100
        self._fsw.close()
        self.sim = Simulation(self.config, mode=self.mode)
        self._fsw = self._start_fsw(self.sim.start_orbit)
        self.sim.attach_fsw(self._fsw)
        self._step_accum = 0.0
        self._refresh_view()

    def _on_tick(self) -> None:
        if self.mode == "live":
            steps = int((datetime.now(UTC) - self.sim.utc).total_seconds())
            if steps > 0:
                self.sim.step(steps)
                self._refresh_view()
        else:
            self._step_accum += self.warp / DISPLAY_HZ
            steps = int(self._step_accum)
            if steps > 0:
                self._step_accum -= steps
                self.sim.step(steps)
                self._refresh_view()

    def _refresh_view(self) -> None:
        hk = self.sim.last_hk
        if hk is None:
            hk = self.sim.sync_fsw()
        width = max(60, self.size.width - 4)

        telemetry, telem_rows = _format_telemetry(hk, width)

        # Chrome outside the map: padding(2) + header(2) + map margin(1) + telem margin(1) + keys(2)
        map_cols, map_rows = map_size(width, max(12, self.size.height - (8 + telem_rows)))

        self.query_one("#header", Static).update(
            _format_header(self.config.name, self.mode, self.warp, hk, map_cols)
        )
        telemetry, _ = _format_telemetry(hk, width, center_width=map_cols)
        self.query_one("#telemetry", Static).update(telemetry)

        # In LIVE the map only changes every few seconds, so skip the redraw when it is identical
        world_map = render_ground_track(
            self.sim.state,
            self.sim.utc,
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
    args = parser.parse_args()

    config = MissionConfig.from_file(args.mission)
    app = KestrelApp(config, mode=args.mode, warp=args.warp)
    app.run()


if __name__ == "__main__":
    main()
