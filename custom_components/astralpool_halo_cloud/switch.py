"""Switch platform for the AstralPool Halo Cloud integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import HaloCloudCoordinator
from .entity import HaloCloudEntity

CLOUD_CONNECTION_DESCRIPTION = SwitchEntityDescription(
    key="cloud_connection",
    name="Cloud Connection",
    icon="mdi:cloud-sync",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up AstralPool Halo Cloud switch entities."""
    coordinator: HaloCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([HaloCloudConnectionSwitch(coordinator)])


class HaloCloudConnectionSwitch(HaloCloudEntity, SwitchEntity):
    """Switch to pause/resume the Halo cloud WebSocket for mobile app access."""

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        """Initialise the cloud connection switch."""
        super().__init__(coordinator, CLOUD_CONNECTION_DESCRIPTION)

    @property
    def available(self) -> bool:
        """Keep the switch available even while paused or disconnected."""
        return True

    @property
    def is_on(self) -> bool:
        """Return True when the cloud connection manager is active (not paused)."""
        return not self.coordinator.cloud_paused

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Resume the Halo cloud WebSocket connection."""
        await self.coordinator.async_resume_cloud()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Pause the Halo cloud WebSocket connection so the app can connect."""
        await self.coordinator.async_pause_cloud()
        self.async_write_ha_state()
