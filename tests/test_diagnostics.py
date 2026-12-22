"""Diagnostics tests."""

from __future__ import annotations

import aiohttp
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.liebherr_localapi.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .conftest import BASE_URL, HOST, FakeAppliance


async def test_diagnostics_redacts_identity(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Diagnostics keep the raw documents but hide serial, service and module ids."""
    diagnostics = await async_get_config_entry_diagnostics(hass, setup_integration)

    assert diagnostics["info"]["serialNo"] == "**REDACTED**"
    assert diagnostics["info"]["serviceNo"] == "**REDACTED**"
    assert diagnostics["info"]["cm"]["ident"] == "**REDACTED**"
    assert diagnostics["info"]["name"] == "BRPSvh 6501"
    assert "PUT /zones/0/temperature" in diagnostics["routes"]
    assert "PUT /zones/0/supercool" not in diagnostics["routes"]
    assert diagnostics["state"]["zones"][0]["temperature"]["displayed"] == 4.9375
    assert diagnostics["entry_state"] == "loaded"
    assert diagnostics["last_error"] is None


async def test_diagnostics_after_failed_setup(
    hass: HomeAssistant,
    appliance: FakeAppliance,
    config_entry: MockConfigEntry,
    serve,
) -> None:
    """A failed setup still gives the error and what was read before it."""
    appliance.state_status = 504
    serve()
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["entry_state"] == "setup_retry"
    assert "HTTP 504" in diagnostics["last_error"]
    assert diagnostics["info"]["name"] == "BRPSvh 6501"
    assert diagnostics["info"]["serialNo"] == "**REDACTED**"
    assert "PUT /zones/0/temperature" in diagnostics["routes"]
    assert diagnostics["state"] is None


async def test_diagnostics_hides_host_in_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Connection errors name the host, which does not belong in a bug report."""
    aioclient_mock.get(
        f"{BASE_URL}/appliance/info",
        exc=aiohttp.ClientError(f"Cannot connect to host {HOST}:8080"),
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert "Cannot connect to host **REDACTED**:8080" in diagnostics["last_error"]


async def test_diagnostics_of_unloaded_entry(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """An entry that is not loaded has only its state to show."""
    assert await hass.config_entries.async_unload(setup_integration.entry_id)

    assert await async_get_config_entry_diagnostics(hass, setup_integration) == {
        "entry_state": "not_loaded"
    }
