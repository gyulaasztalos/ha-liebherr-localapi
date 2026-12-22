"""The Liebherr LocalAPI integration."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import LiebherrClient
from .coordinator import LiebherrConfigEntry, LiebherrCoordinator
from .entity import appliance_device

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: LiebherrConfigEntry) -> bool:
    """Set up a Liebherr appliance from a config entry."""
    client = LiebherrClient(
        async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT]
    )
    coordinator = LiebherrCoordinator(hass, entry, client)
    # Set before the first refresh, so that diagnostics can show what was read
    # when setup fails
    entry.runtime_data = coordinator
    await coordinator.async_config_entry_first_refresh()

    # Register the appliance first: zone devices are its child devices, and a
    # parent must exist before its children
    coordinator.device_id = (
        dr.async_get(hass)
        .async_get_or_create(
            config_entry_id=entry.entry_id, **appliance_device(coordinator)
        )
        .id
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LiebherrConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
