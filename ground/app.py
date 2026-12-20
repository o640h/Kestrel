"""Phase 1 Textual dashboard for Kestrel: quiet columns and braille ground track."""

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import Static

from ground.map import map_size, render_ground_track
from world.frames import eci_to_geodetic
from world.orbit import rk4_step
from world.sim import MissionConfig, RunMode, Simulation, Telemetry
from world.sun import is_in_eclipse, sun_direction_eci

DEFAULT_MISSION = Path("missions/sso.toml")
DISPLAY_HZ = 12.0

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


def _format_header(name: str, mode: RunMode, warp: int, tlm: Telemetry, width: int) -> Text:
    """Single calm header line: name, mode, sunlit/eclipse on left; UTC on right."""
    left = Text()
    left.append(name, style=f"bold {_VALUE}")
    left.append("   ")

    mode_label = "live" if mode == "live" else f"scenario {warp}x"
    left.append(mode_label, style=_ACCENT)
    left.append(" · ", style=_DIM)

    if tlm.in_eclipse:
        left.append("eclipse", style=_AMBER)
    else:
        left.append("sunlit", style="#dbe4f0")

    right_str = tlm.utc.strftime("%Y-%m-%d  %H:%M:%S UTC")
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


def _format_telemetry(tlm: Telemetry, width: int) -> Text:
    """Compact 3-column telemetry block, centred cleanly beneath the map."""
    alt_km = tlm.alt_m / 1_000.0
    period_min = tlm.period_s / 60.0
    lat_hem = "N" if tlm.lat_deg >= 0 else "S"
    lon_hem = "E" if tlm.lon_deg >= 0 else "W"
    sun_style = _AMBER if tlm.in_eclipse else _VALUE
    col_gap = "      "

    rows = [
        (
            _format_cell("altitude", f"{alt_km:6.1f}", "km ", 10, _VALUE),
            _format_cell("latitude", f"{abs(tlm.lat_deg):6.2f}°", lat_hem, 11, _VALUE),
            _format_cell("met", f"{_format_met(tlm.met_s):<13}", "", 5, _VALUE),
        ),
        (
            _format_cell("period", f"{period_min:6.2f}", "min", 10, _VALUE),
            _format_cell("longitude", f"{abs(tlm.lon_deg):6.2f}°", lon_hem, 11, _VALUE),
            _format_cell(
                "sun", f"{'eclipse' if tlm.in_eclipse else 'sunlit':<13}", "", 5, sun_style
            ),
        ),
    ]

    out = Text()
    for i, (left, mid, right) in enumerate(rows):
        row_len = len(left.plain) + len(mid.plain) + len(right.plain) + 2 * len(col_gap)
        left_pad = max(0, (width - row_len) // 2)

        out.append(" " * left_pad)
        out.append_text(left)
        out.append(col_gap)
        out.append_text(mid)
        out.append(col_gap)
        out.append_text(right)
        if i < len(rows) - 1:
            out.append("\n")
    return out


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
        height: 2;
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
        self._step_accum = 0.0
        self._shown_map: Text | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield Static(id="map")
        yield Static(id="telemetry")
        yield Static(id="spacer")
        yield Static(id="keys")

    def on_mount(self) -> None:
        self._refresh_view()
        self.set_interval(1.0 / DISPLAY_HZ, self._on_tick)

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
        self.sim = Simulation(self.config, mode=self.mode)
        self._step_accum = 0.0
        self._refresh_view()

    def _on_tick(self) -> None:
        if self.mode == "live":
            elapsed = (datetime.now(UTC) - self.sim.utc).total_seconds()
            whole = int(elapsed)
            if whole > 0:
                self.sim.step(whole)
            frac = max(0.0, min(0.999, (datetime.now(UTC) - self.sim.utc).total_seconds()))
        else:
            self._step_accum += self.warp / DISPLAY_HZ
            steps = int(self._step_accum)
            if steps > 0:
                self._step_accum -= steps
                self.sim.step(steps)
            frac = self._step_accum

        self._refresh_view(sub_second=frac)

    def _display_telemetry(self, sub_second: float) -> Telemetry:
        """Read-only sub-second RK4 interpolation for smooth display without altering 1 s sim."""
        if sub_second <= 1e-4:
            return self.sim.telemetry()
        interp_state = rk4_step(self.sim.state, sub_second)
        interp_utc = self.sim.utc + timedelta(seconds=sub_second)
        lat, lon, alt = eci_to_geodetic(interp_state, interp_utc)
        sun_dir = sun_direction_eci(interp_utc)
        return Telemetry(
            utc=interp_utc,
            met_s=(interp_utc - self.config.launch_epoch).total_seconds(),
            state=interp_state,
            lat_deg=lat,
            lon_deg=lon,
            alt_m=alt,
            period_s=self.sim.period_s,
            in_eclipse=is_in_eclipse(interp_state, sun_dir),
        )

    def _refresh_view(self, sub_second: float = 0.0) -> None:
        tlm = self._display_telemetry(sub_second)
        width = max(60, self.size.width - 4)

        # Everything except the map, with its spacing, takes 10 rows
        map_cols, map_rows = map_size(width, max(12, self.size.height - 10))

        self.query_one("#header", Static).update(
            _format_header(self.config.name, self.mode, self.warp, tlm, map_cols)
        )
        self.query_one("#telemetry", Static).update(_format_telemetry(tlm, map_cols))

        # In LIVE the map only changes every few seconds, so skip the redraw when it is identical
        world_map = render_ground_track(
            tlm.state,
            tlm.utc,
            tlm.lat_deg,
            tlm.lon_deg,
            tlm.period_s,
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
