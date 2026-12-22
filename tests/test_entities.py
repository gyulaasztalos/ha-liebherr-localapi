"""Entity state, polling and control tests."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    mock_restore_cache_with_extra_data,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)
from yarl import URL

from custom_components.liebherr_localapi.const import SCAN_INTERVAL
from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_STATE_CHANGED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError

from .conftest import BASE_URL, FakeAppliance

PREFIX = "liebherr_brpsvh_6501"


async def _poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Advance time by one scan interval and let the coordinator refresh."""
    freezer.tick(SCAN_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _calls(aioclient_mock: AiohttpClientMocker, method: str, path: str) -> list:
    url = URL(f"{BASE_URL}/{path}")
    return [
        data
        for call_method, call_url, data, _ in aioclient_mock.mock_calls
        if call_method.upper() == method and call_url == url
    ]


@pytest.mark.usefixtures("setup_integration")
async def test_sensor_values(hass: HomeAssistant) -> None:
    """Sensors read the documented fields of the real fridge."""
    temperature = hass.states.get(f"sensor.{PREFIX}_temperature")
    assert float(temperature.state) == 4.9375
    assert temperature.attributes["unit_of_measurement"] == "°C"
    assert temperature.attributes["state_class"] == "measurement"

    # The limits are the alarm temperatures themselves (setpoint 5 ± 3)
    high = hass.states.get(f"sensor.{PREFIX}_high_temperature_alarm_threshold")
    low = hass.states.get(f"sensor.{PREFIX}_low_temperature_alarm_threshold")
    assert float(high.state) == 8
    assert float(low.state) == 2
    assert hass.states.get(f"sensor.{PREFIX}_failure_codes").state == "none"
    assert hass.states.get(f"binary_sensor.{PREFIX}_door").state == STATE_OFF
    assert hass.states.get(f"binary_sensor.{PREFIX}_cooling").state == STATE_ON
    assert float(hass.states.get(f"number.{PREFIX}_target_temperature").state) == 5


async def test_alarm_confirmed_attribute(
    hass: HomeAssistant,
    appliance: FakeAppliance,
    serve,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Alarm state 2 (active and confirmed) is on, with confirmed=True."""
    appliance.zone_state["doorAlarm"]["state"] = 2
    serve()
    await _poll(hass, freezer)

    door_alarm = hass.states.get(f"binary_sensor.{PREFIX}_door_alarm")
    assert door_alarm.state == STATE_ON
    assert door_alarm.attributes["confirmed"] is True


async def test_missing_fields_are_unknown(
    hass: HomeAssistant,
    appliance: FakeAppliance,
    serve,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A field the appliance leaves out is unknown, not "closed" or "no alarm"."""
    appliance.zone_state = {"temperature": appliance.zone_state["temperature"]}
    appliance.state = {"state": 4}
    serve()
    await _poll(hass, freezer)

    states = {
        state.entity_id: state.state for state in hass.states.async_all("binary_sensor")
    }
    assert len(states) == 11
    assert set(states.values()) == {STATE_UNKNOWN}
    assert hass.states.get(f"sensor.{PREFIX}_failure_codes").state == STATE_UNKNOWN


@pytest.mark.parametrize(
    ("failure_alarm", "expected"),
    [
        ({"state": 1, "codes": [12, 34]}, "12, 34"),
        ({"state": 0}, "none"),
        ({"state": 1}, STATE_UNKNOWN),
    ],
    ids=["codes", "no-failure-without-codes", "failure-without-codes"],
)
async def test_failure_codes(
    hass: HomeAssistant,
    appliance: FakeAppliance,
    serve,
    setup_integration: MockConfigEntry,
    *,
    freezer: FrozenDateTimeFactory,
    failure_alarm: dict,
    expected: str,
) -> None:
    """Codes are listed; "none" needs the appliance to say there is no failure."""
    appliance.state["failureAlarm"] = failure_alarm
    serve()
    await _poll(hass, freezer)

    assert hass.states.get(f"sensor.{PREFIX}_failure_codes").state == expected


async def test_other_appliance_after_outage(
    hass: HomeAssistant,
    appliance: FakeAppliance,
    serve,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After an outage, another appliance on the same address is not read as ours."""
    entity_id = f"sensor.{PREFIX}_temperature"
    serial = appliance.info["serialNo"]

    appliance.state_status = 504
    serve()
    await _poll(hass, freezer)
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    appliance.state_status = 200
    appliance.info["serialNo"] = "11.111.111.1"
    serve()
    for _ in range(2):
        await _poll(hass, freezer)
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    appliance.info["serialNo"] = serial
    serve()
    await _poll(hass, freezer)
    assert float(hass.states.get(entity_id).state) == 4.9375


async def test_temperature_published_every_poll(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An unchanged temperature still produces a state update on each poll."""
    entity_id = f"sensor.{PREFIX}_temperature"
    events = async_capture_events(hass, EVENT_STATE_CHANGED)

    await _poll(hass, freezer)
    await _poll(hass, freezer)

    updates = [e for e in events if e.data["entity_id"] == entity_id]
    assert len(updates) == 2
    assert all(float(e.data["new_state"].state) == 4.9375 for e in updates)


async def test_unavailable_while_appliance_fails(
    hass: HomeAssistant,
    appliance: FakeAppliance,
    serve,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A failed poll marks entities unavailable; the next good poll restores them."""
    entity_id = f"sensor.{PREFIX}_temperature"

    appliance.state_status = 504
    serve()
    await _poll(hass, freezer)
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    appliance.state_status = 200
    serve()
    await _poll(hass, freezer)
    assert float(hass.states.get(entity_id).state) == 4.9375


@pytest.mark.usefixtures("setup_integration")
async def test_set_target_temperature(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The setpoint is written as a whole number for a 1-degree resolution zone."""
    await hass.services.async_call(
        "number",
        "set_value",
        {ATTR_ENTITY_ID: f"number.{PREFIX}_target_temperature", "value": 6},
        blocking=True,
    )
    assert _calls(aioclient_mock, "PUT", "zones/0/temperature") == [{"value": 6}]


async def test_target_temperature_default_range_in_fahrenheit(
    hass: HomeAssistant,
    appliance: FakeAppliance,
    config_entry: MockConfigEntry,
    serve,
) -> None:
    """Without a Fahrenheit range, the default range is still -30..30 °C."""
    del appliance.zone_info["temperature"]["fahrenheit"]
    appliance.zone_state["temperature"]["unit"] = 1
    appliance.zone_state["temperature"]["setpoint"] = 41
    serve()

    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    # Shown in the metric test instance's °C
    state = hass.states.get(f"number.{PREFIX}_target_temperature")
    assert state.attributes["min"] == pytest.approx(-30)
    assert state.attributes["max"] == pytest.approx(30)
    assert float(state.state) == pytest.approx(5)


@pytest.mark.usefixtures("setup_integration")
async def test_door_alarm_delay_written_and_shown(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The write-only door alarm delay shows the last value written."""
    entity_id = f"number.{PREFIX}_door_alarm_delay"
    assert hass.states.get(entity_id).state == "unknown"

    await hass.services.async_call(
        "number", "set_value", {ATTR_ENTITY_ID: entity_id, "value": 90}, blocking=True
    )
    assert _calls(aioclient_mock, "PUT", "zones/0/door/alarm/delay") == [{"value": 90}]
    assert float(hass.states.get(entity_id).state) == 90


async def test_door_alarm_delay_restored(
    hass: HomeAssistant, config_entry: MockConfigEntry, serve
) -> None:
    """The last written door alarm delay survives a restart."""
    entity_id = f"number.{PREFIX}_door_alarm_delay"
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(entity_id, "90"),
                {
                    "native_max_value": 255,
                    "native_min_value": 0,
                    "native_step": 1,
                    "native_unit_of_measurement": "s",
                    "native_value": 90,
                },
            )
        ],
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert float(hass.states.get(entity_id).state) == 90


@pytest.mark.usefixtures("setup_integration")
async def test_set_alarm_repeat_time(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The temperature alarm repeat time is written in minutes."""
    await hass.services.async_call(
        "number",
        "set_value",
        {
            ATTR_ENTITY_ID: f"number.{PREFIX}_temperature_alarm_repeat_time",
            "value": 30,
        },
        blocking=True,
    )
    assert _calls(aioclient_mock, "PUT", "zones/0/temperature/alarm/refresh-time") == [
        {"value": 30}
    ]


async def test_humidity_controls(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    appliance: FakeAppliance,
    serve,
    config_entry: MockConfigEntry,
) -> None:
    """Humidity setpoint and humidifier mode are shown and written."""
    appliance.zone_info["caps"] |= {"humidity": 1, "humidifier": 1}
    appliance.zone_info["humidity"] = {"min": 40, "max": 80}
    appliance.zone_state["humidity"] = {"setpoint": 60, "displayed": 58}
    appliance.zone_state["humidifier"] = {"mode": 1}
    appliance.routes |= {
        ("PUT", "zones/0/humidity"),
        ("PUT", "zones/0/humidifier/mode"),
    }
    serve()
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    humidity = hass.states.get(f"number.{PREFIX}_target_humidity")
    assert float(humidity.state) == 60
    assert humidity.attributes["min"] == 40
    assert humidity.attributes["max"] == 80
    assert hass.states.get(f"select.{PREFIX}_humidifier").state == "low"

    await hass.services.async_call(
        "number",
        "set_value",
        {ATTR_ENTITY_ID: humidity.entity_id, "value": 65},
        blocking=True,
    )
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: f"select.{PREFIX}_humidifier", "option": "high"},
        blocking=True,
    )
    assert _calls(aioclient_mock, "PUT", "zones/0/humidity") == [{"value": 65}]
    assert _calls(aioclient_mock, "PUT", "zones/0/humidifier/mode") == [{"state": 3}]


@pytest.mark.usefixtures("setup_integration")
async def test_acoustic_alarm_switch(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Switching writes {"state": 0|1} to the setting route."""
    entity_id = f"switch.{PREFIX}_acoustic_alarm"
    assert hass.states.get(entity_id).state == STATE_ON

    await hass.services.async_call(
        "switch", "turn_off", {ATTR_ENTITY_ID: entity_id}, blocking=True
    )
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: entity_id}, blocking=True
    )
    assert _calls(aioclient_mock, "PUT", "appliance/setting/acoustic-alarm") == [
        {"state": 0},
        {"state": 1},
    ]


async def test_confirm_alarm_button(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    appliance: FakeAppliance,
    serve,
    config_entry: MockConfigEntry,
) -> None:
    """Confirm buttons send DELETE to the alarm route."""
    appliance.zone_state["powerFailureAlarm"]["upper"]["state"] = 1
    serve()
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "button",
        "press",
        {
            ATTR_ENTITY_ID: f"button.{PREFIX}_confirm_power_failure_high_temperature_alarm"
        },
        blocking=True,
    )
    calls = _calls(aioclient_mock, "DELETE", "zones/0/alarm/power-failure-alarm/upper")
    assert len(calls) == 1


@pytest.mark.parametrize(
    "alarm_state", [0, 2], ids=["no-active-alarm", "already-confirmed"]
)
@pytest.mark.usefixtures("setup_integration")
async def test_confirm_without_unconfirmed_alarm_is_a_no_op(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    appliance: FakeAppliance,
    serve,
    *,
    freezer: FrozenDateTimeFactory,
    alarm_state: int,
) -> None:
    """With nothing to confirm, the press succeeds but nothing is sent.

    Confirming an alarm that has already cleared makes the appliance report it as
    active and confirmed again until its next state update.
    """
    entity_id = f"button.{PREFIX}_confirm_power_failure_high_temperature_alarm"
    appliance.zone_state["powerFailureAlarm"]["upper"]["state"] = alarm_state
    serve()
    await _poll(hass, freezer)
    assert hass.states.get(entity_id).state != STATE_UNAVAILABLE

    await hass.services.async_call(
        "button", "press", {ATTR_ENTITY_ID: entity_id}, blocking=True
    )
    assert not _calls(
        aioclient_mock, "DELETE", "zones/0/alarm/power-failure-alarm/upper"
    )


@pytest.mark.parametrize(
    ("polled", "current", "sent"),
    [(0, 1, 1), (1, 0, 0)],
    ids=["started-since-poll", "cleared-since-poll"],
)
async def test_confirm_uses_the_current_alarm_state(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    appliance: FakeAppliance,
    serve,
    config_entry: MockConfigEntry,
    *,
    polled: int,
    current: int,
    sent: int,
) -> None:
    """The press acts on the alarm as it is now, not as of the last poll."""
    appliance.zone_state["doorAlarm"]["state"] = polled
    serve()
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    appliance.zone_state["doorAlarm"]["state"] = current
    serve()
    await hass.services.async_call(
        "button",
        "press",
        {ATTR_ENTITY_ID: f"button.{PREFIX}_confirm_door_alarm"},
        blocking=True,
    )
    assert len(_calls(aioclient_mock, "DELETE", "zones/0/door/alarm")) == sent


async def test_confirm_fails_when_state_cannot_be_read(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    appliance: FakeAppliance,
    serve,
    setup_integration: MockConfigEntry,
) -> None:
    """Without the current state, the press fails instead of claiming success."""
    appliance.state_status = 504
    serve()

    with pytest.raises(HomeAssistantError, match="HTTP 504"):
        await hass.services.async_call(
            "button",
            "press",
            {ATTR_ENTITY_ID: f"button.{PREFIX}_confirm_door_alarm"},
            blocking=True,
        )
    assert not _calls(aioclient_mock, "DELETE", "zones/0/door/alarm")


async def test_rejected_write_raises(
    hass: HomeAssistant,
    appliance: FakeAppliance,
    serve,
    setup_integration: MockConfigEntry,
) -> None:
    """An error status from the appliance surfaces as a HomeAssistantError."""
    appliance.write_status = 409
    serve()

    with pytest.raises(HomeAssistantError, match="HTTP 409"):
        await hass.services.async_call(
            "number",
            "set_value",
            {ATTR_ENTITY_ID: f"number.{PREFIX}_target_temperature", "value": 6},
            blocking=True,
        )
