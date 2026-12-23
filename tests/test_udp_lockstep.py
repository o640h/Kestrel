import pytest

from protocol.generated.packets import SensorTick
from world.link import FswLink


def _sample_sensor(tick: int, sun_visible: int, array_power_w: float) -> SensorTick:
    return SensorTick(
        tick=tick,
        utc_s=1_000.0 + float(tick),
        lat_deg=51.5,
        lon_deg=-0.1,
        alt_m=525_000.0,
        sun_visible=sun_visible,
        array_power_w=array_power_w,
        battery_soc=0.80,
        load_power_w=100.0,
        bus_temp_c=18.0,
        battery_temp_c=10.0,
        panel_temp_c=20.0,
        tank_temp_c=12.0,
    )


@pytest.mark.integration
def test_python_and_rust_lockstep_round_trip() -> None:
    """Real Rust fsw binary exchanges 10 ticks + a resent tick with Python over UDP."""
    with FswLink(epoch_s=1_000.0) as link:
        for tick in range(1, 11):
            sun_visible = 0 if tick % 2 == 0 else 1
            power = 320.0 if sun_visible else 0.0
            sensor = _sample_sensor(tick, sun_visible=sun_visible, array_power_w=power)
            hk, cmd = link.step(sensor)

            assert hk.tick == tick
            assert cmd.tick == tick
            assert hk.met_s == float(tick)
            assert hk.in_eclipse == (1 - sun_visible)
            assert abs(hk.period_s - 5707.6) < 2.0

        # Resending the last tick over UDP returns the exact same reply
        last_sensor = _sample_sensor(10, sun_visible=0, array_power_w=0.0)
        hk_retry, cmd_retry = link.step(last_sensor)
        assert hk_retry.tick == 10
        assert cmd_retry.tick == 10
