"""Select platform for the AstralPool Halo Cloud integration."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import struct
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import HaloCloudCoordinator
from .entity import HaloCloudEntity


@dataclass(frozen=True, kw_only=True)
class HaloSelectEntityDescription(SelectEntityDescription):
    """Describes a Halo Cloud select entity."""

    value_fn: Callable[[Any], str | None] | None = None
    command_fn: Callable[[Any, str], Awaitable[None]] | None = None
    attributes_fn: Callable[[Any], dict[str, Any]] | None = None


MODE_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="mode_select",
    name="System Mode",
)

PUMP_SPEED_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="pump_speed_select",
    name="Pump Speed Control",
)

# AstralPool SLX / FLX colour palette (lighting model 0).
SLX_FLX_COLOURS: dict[str, int] = {
    "Blue": 0,
    "Magenta": 1,
    "Red": 2,
    "Orange": 3,
    "Green": 4,
    "Aqua": 5,
    "White": 6,
    "Custom Colour": 7,
    "Custom Pattern": 8,
    "Rainbow": 9,
    "Ocean": 10,
    "Disco": 11,
}
_SLX_FLX_COLOUR_LIST = list(SLX_FLX_COLOURS.keys())
_LIGHT_MODE_ACTIONS = {"Off": 3, "On": 4, "Auto": 2}


def _zone_light_mode(data: Any, zone_idx: int) -> str | None:
    """Decode mode (Off/On/Auto) for a specific lighting zone index (0-3) from raw 0x012C."""
    raw = (getattr(data, "raw_payloads", None) or {}).get(0x012C)
    if raw and len(raw) >= 12 and 0 <= zone_idx < 4:
        mode_byte = raw[3 + zone_idx]
        flags = raw[3 + 8]
        is_on = bool(flags & (1 << zone_idx))
        if mode_byte == 1:
            return "Auto"
        if is_on:
            return "On"
        return "Off"
    if zone_idx == 0:
        return getattr(data, "light_mode", None)
    return None


def _zone_light_colour(data: Any, zone_idx: int) -> str | None:
    """Decode SLX/FLX colour name for a specific lighting zone index (0-3) from raw 0x012C."""
    raw = (getattr(data, "raw_payloads", None) or {}).get(0x012C)
    if raw and len(raw) >= 12 and 0 <= zone_idx < 4:
        val = raw[3 + 4 + zone_idx]
        if 0 <= val < len(_SLX_FLX_COLOUR_LIST):
            return _SLX_FLX_COLOUR_LIST[val]
    if zone_idx == 0:
        return getattr(data, "light_colour", None)
    return None


async def _set_zone_light_mode(client: Any, zone_idx: int, option: str) -> None:
    """Send 0x01F5 zone mode command directly and optimistically update raw 0x012C."""
    action = _LIGHT_MODE_ACTIONS.get(option)
    if action is None:
        raise ValueError(f"Invalid light mode: {option}")
    payload = bytes([action, zone_idx & 0xFF]).ljust(17, b"\x00")
    cmd = bytes([0x03]) + struct.pack("<H", 0x01F5) + payload
    await client.send_command(cmd)
    raw = (getattr(client.data, "raw_payloads", None) or {}).get(0x012C)
    if raw and len(raw) >= 12 and 0 <= zone_idx < 4:
        buf = bytearray(raw)
        if option == "Auto":
            buf[3 + zone_idx] = 1
        elif option == "On":
            buf[3 + zone_idx] = 2
            buf[3 + 8] |= 1 << zone_idx
        else:
            buf[3 + zone_idx] = 0
            buf[3 + 8] &= ~(1 << zone_idx)
        client.data.raw_payloads[0x012C] = bytes(buf)
    if zone_idx == 0:
        client.data.light_mode = option
    await asyncio.sleep(0.6)
    await client.request_data(0x012C)


async def _set_zone_light_colour(client: Any, zone_idx: int, option: str) -> None:
    """Send 0x01F5 SetZoneColour command directly and optimistically update raw 0x012C."""
    colour_val = SLX_FLX_COLOURS[option]
    payload = bytes([5, zone_idx & 0xFF, colour_val & 0xFF]).ljust(17, b"\x00")
    cmd = bytes([0x03]) + struct.pack("<H", 0x01F5) + payload
    await client.send_command(cmd)
    raw = (getattr(client.data, "raw_payloads", None) or {}).get(0x012C)
    if raw and len(raw) >= 12 and 0 <= zone_idx < 4:
        buf = bytearray(raw)
        buf[3 + 4 + zone_idx] = colour_val
        client.data.raw_payloads[0x012C] = bytes(buf)
    if zone_idx == 0:
        client.data.light_colour = option
    await asyncio.sleep(0.6)
    await client.request_data(0x012C)


LIGHT_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="light_mode_select",
    name="Light Mode",
    options=["Off", "On", "Auto"],
    entity_registry_enabled_default=True,
    value_fn=lambda data: _zone_light_mode(data, 0),
    command_fn=lambda client, option: _set_zone_light_mode(client, 0, option),
)

LIGHT_COLOUR_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="light_colour_select",
    name="Light Colour",
    options=list(SLX_FLX_COLOURS.keys()),
    entity_registry_enabled_default=True,
    value_fn=lambda data: _zone_light_colour(data, 0),
    command_fn=lambda client, option: _set_zone_light_colour(client, 0, option),
)

LIGHT_Z2_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="light_zone_2_mode_select",
    name="Light Zone 2 Mode",
    options=["Off", "On", "Auto"],
    entity_registry_enabled_default=True,
    value_fn=lambda data: _zone_light_mode(data, 1),
    command_fn=lambda client, option: _set_zone_light_mode(client, 1, option),
)

LIGHT_Z2_COLOUR_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="light_zone_2_colour_select",
    name="Light Zone 2 Colour",
    options=list(SLX_FLX_COLOURS.keys()),
    entity_registry_enabled_default=True,
    value_fn=lambda data: _zone_light_colour(data, 1),
    command_fn=lambda client, option: _set_zone_light_colour(client, 1, option),
)

_EQUIPMENT_SLOT_MODES = {0: "Off", 1: "Auto", 2: "On"}
_EQUIPMENT_MODE_TO_VAL = {"Off": 0, "Auto": 1, "On": 2}


def _equipment_slot_mode(data: Any, slot_idx: int) -> str | None:
    """Decode mode (Off/Auto/On) for an equipment slot (0-11) from raw cmd 0x00C9."""
    raw = (getattr(data, "raw_payloads", None) or {}).get(0x00C9)
    if not raw or len(raw) < 3 + slot_idx + 1:
        return None
    val = raw[3 + slot_idx]
    if val == 0xFF:
        return None
    return _EQUIPMENT_SLOT_MODES.get(val)


def _equipment_slot_running(data: Any, slot_idx: int) -> bool:
    """Decode hardware running bit for an equipment slot (1-5) from raw cmd 0x00C9 byte 12."""
    raw = (getattr(data, "raw_payloads", None) or {}).get(0x00C9)
    if raw and len(raw) >= 16 and 1 <= slot_idx <= 8:
        return bool(raw[15] & (1 << (slot_idx - 1)))
    if slot_idx == 1:
        return bool(getattr(data, "pump_is_operating", False))
    return _equipment_slot_mode(data, slot_idx) == "On"


async def _set_equipment_slot_mode(client: Any, slot_idx: int, option: str) -> None:
    """Send 0x01F4 equipment command and optimistically update + refresh 0x00C9 readback."""
    await client.set_equipment_mode(slot_idx, option)
    raw = (getattr(client.data, "raw_payloads", None) or {}).get(0x00C9)
    if raw and len(raw) >= 3 + slot_idx + 1:
        buf = bytearray(raw)
        buf[3 + slot_idx] = _EQUIPMENT_MODE_TO_VAL.get(option, 0)
        client.data.raw_payloads[0x00C9] = bytes(buf)
    await client.request_data(0x00C9)


SPA_JETS_SLOT2_DESCRIPTION = HaloSelectEntityDescription(
    key="equipment_slot_2_select",
    name="Equipment Slot 2 Mode",
    options=["Off", "Auto", "On"],
    entity_registry_enabled_default=True,
    value_fn=lambda data: _equipment_slot_mode(data, 2),
    command_fn=lambda client, option: _set_equipment_slot_mode(client, 2, option),
    attributes_fn=lambda data: {"running": _equipment_slot_running(data, 2)},
)

EQUIPMENT_SLOT3_DESCRIPTION = HaloSelectEntityDescription(
    key="equipment_slot_3_select",
    name="Equipment Slot 3 Mode",
    options=["Off", "Auto", "On"],
    entity_registry_enabled_default=True,
    value_fn=lambda data: _equipment_slot_mode(data, 3),
    command_fn=lambda client, option: _set_equipment_slot_mode(client, 3, option),
    attributes_fn=lambda data: {"running": _equipment_slot_running(data, 3)},
)

EQUIPMENT_SLOT4_DESCRIPTION = HaloSelectEntityDescription(
    key="equipment_slot_4_select",
    name="Equipment Slot 4 Mode",
    options=["Off", "Auto", "On"],
    entity_registry_enabled_default=True,
    value_fn=lambda data: _equipment_slot_mode(data, 4),
    command_fn=lambda client, option: _set_equipment_slot_mode(client, 4, option),
    attributes_fn=lambda data: {"running": _equipment_slot_running(data, 4)},
)

PUMP_2_SLOT5_DESCRIPTION = HaloSelectEntityDescription(
    key="pump_2_mode_select",
    name="Equipment Slot 5 Mode (Pump 2)",
    options=["Off", "Auto", "On"],
    entity_registry_enabled_default=True,
    value_fn=lambda data: _equipment_slot_mode(data, 5),
    command_fn=lambda client, option: _set_equipment_slot_mode(client, 5, option),
    attributes_fn=lambda data: {"running": _equipment_slot_running(data, 5)},
)

BLADE_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="blade_mode_select",
    name="Blade Mode",
    options=["Off", "Auto", "On"],
    entity_registry_enabled_default=True,
    value_fn=lambda data: data.blade_mode,
    command_fn=lambda client, option: client.set_blade_mode(option),
)

JETS_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="jets_mode_select",
    name="Jets Mode",
    options=["Off", "Auto", "On"],
    entity_registry_enabled_default=True,
    value_fn=lambda data: data.jets_mode,
    command_fn=lambda client, option: client.set_jets_mode(option),
)

HEATER_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="heater_mode_select",
    name="Heater Mode Control",
    options=["Off", "On"],
    value_fn=lambda data: data.heater_mode,
    command_fn=lambda client, option: client.set_heater_off() if option == "Off" else client.set_heater_on(),
)


ACID_DOSING_OPTIONS = [
    "Resume now",
    "Off 1 minute",
    "Off 2 minutes",
    "Off 3 minutes",
    "Off 4 minutes",
    "Off 5 minutes",
    "Off 15 minutes",
    "Off 30 minutes",
    "Off 45 minutes",
    "Off 1 hour",
    "Off 2 hours",
    "Off 3 hours",
    "Off 6 hours",
    "Off 12 hours",
    "Off 24 hours",
    "Off indefinitely",
]

ACID_DOSING_MINUTES = {
    "Off 1 minute": 1,
    "Off 2 minutes": 2,
    "Off 3 minutes": 3,
    "Off 4 minutes": 4,
    "Off 5 minutes": 5,
    "Off 15 minutes": 15,
    "Off 30 minutes": 30,
    "Off 45 minutes": 45,
    "Off 1 hour": 60,
    "Off 2 hours": 120,
    "Off 3 hours": 180,
    "Off 6 hours": 360,
    "Off 12 hours": 720,
    "Off 24 hours": 1440,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up AstralPool Halo Cloud select entities."""
    coordinator: HaloCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            HaloModeSelect(coordinator),
            HaloPumpSpeedSelect(coordinator),
            HaloActionSelect(coordinator, LIGHT_SELECT_DESCRIPTION),
            HaloActionSelect(coordinator, LIGHT_COLOUR_SELECT_DESCRIPTION),
            HaloActionSelect(coordinator, LIGHT_Z2_SELECT_DESCRIPTION),
            HaloActionSelect(coordinator, LIGHT_Z2_COLOUR_SELECT_DESCRIPTION),
            HaloActionSelect(coordinator, SPA_JETS_SLOT2_DESCRIPTION),
            HaloActionSelect(coordinator, EQUIPMENT_SLOT3_DESCRIPTION),
            HaloActionSelect(coordinator, EQUIPMENT_SLOT4_DESCRIPTION),
            HaloActionSelect(coordinator, PUMP_2_SLOT5_DESCRIPTION),
            HaloActionSelect(coordinator, BLADE_SELECT_DESCRIPTION),
            HaloActionSelect(coordinator, JETS_SELECT_DESCRIPTION),
            HaloActionSelect(coordinator, HEATER_SELECT_DESCRIPTION),
            HaloAcidDosingSelect(coordinator),
        ]
    )


class HaloModeSelect(HaloCloudEntity, SelectEntity):
    """Representation of the Halo system mode selector."""

    _attr_options = ["Off", "Auto", "On"]

    @property
    def available(self) -> bool:
        """Only allow control while the cloud session is actively connected."""
        return super().available and self.coordinator.client.data.connected

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        """Initialise the mode selector."""
        super().__init__(coordinator, MODE_SELECT_DESCRIPTION)

    @property
    def current_option(self) -> str | None:
        """Return the current selected mode (preferring 0x00C9 Slot 1 readback over 0x0068 guess)."""
        data = self.coordinator.data
        if data is None:
            return None
        slot1 = _equipment_slot_mode(data, 1)
        if slot1 in self._attr_options:
            return slot1
        if data.mode in self._attr_options:
            return data.mode
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return hardware running state for Pump 1 from 0x00C9 byte 12 bit 0."""
        data = self.coordinator.data
        if data is None:
            return {}
        return {"running": _equipment_slot_running(data, 1)}

    async def async_select_option(self, option: str) -> None:
        """Set the selected system / Pump 1 mode."""
        client = self.coordinator.client
        if not client.data.connected:
            raise HomeAssistantError("Chlorinator cloud is not connected")
        if option == "Off":
            await client.set_mode_off()
        elif option == "Auto":
            await client.set_mode_auto()
        elif option == "On":
            await client.set_mode_manual()
        else:
            raise ValueError(f"Invalid option: {option}")
        await _set_equipment_slot_mode(client, 1, option)
        self.coordinator.async_set_updated_data(client.data)


class HaloPumpSpeedSelect(HaloCloudEntity, SelectEntity):
    """Representation of the Halo manual pump speed selector."""

    _attr_options = ["Low", "Medium", "High"]

    @property
    def available(self) -> bool:
        """Only allow control while the cloud session is actively connected."""
        return super().available and self.coordinator.client.data.connected

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        """Initialise the pump-speed selector."""
        super().__init__(coordinator, PUMP_SPEED_SELECT_DESCRIPTION)

    @property
    def current_option(self) -> str | None:
        """Return the current pump-speed selection when known."""
        data = self.coordinator.data
        if data is None:
            return None
        if data.pump_speed in self._attr_options:
            return data.pump_speed
        return None

    async def async_select_option(self, option: str) -> None:
        """Set the selected manual pump speed."""
        client = self.coordinator.client
        if not client.data.connected:
            raise HomeAssistantError("Chlorinator cloud is not connected")
        await client.set_mode_manual()
        if option == "Low":
            await client.set_pump_speed_low()
        elif option == "Medium":
            await client.set_pump_speed_medium()
        elif option == "High":
            await client.set_pump_speed_high()
        else:
            raise ValueError(f"Invalid option: {option}")


class HaloActionSelect(HaloCloudEntity, SelectEntity):
    """Generic app-style action select for controls with discrete states."""

    entity_description: HaloSelectEntityDescription

    @property
    def available(self) -> bool:
        """Only allow control while the cloud session is actively connected."""
        return super().available and self.coordinator.client.data.connected

    def __init__(self, coordinator: HaloCloudCoordinator, description: HaloSelectEntityDescription) -> None:
        super().__init__(coordinator, description)
        self._attr_options = list(description.options or [])

    @property
    def current_option(self) -> str | None:
        data = self.coordinator.data
        if data is None or self.entity_description.value_fn is None:
            return None
        value = self.entity_description.value_fn(data)
        if value in self._attr_options:
            return value
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if data is None or self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(data)

    async def async_select_option(self, option: str) -> None:
        client = self.coordinator.client
        if not client.data.connected:
            raise HomeAssistantError("Chlorinator cloud is not connected")
        if option not in self._attr_options:
            raise ValueError(f"Invalid option: {option}")
        if self.entity_description.command_fn is None:
            raise HomeAssistantError("This control is not configured")
        await self.entity_description.command_fn(client, option)
        self.coordinator.async_set_updated_data(client.data)


class HaloAcidDosingSelect(HaloCloudEntity, SelectEntity):
    """Action select for acid dosing hold presets."""

    _attr_options = ACID_DOSING_OPTIONS

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.client.data.connected

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        super().__init__(
            coordinator,
            HaloSelectEntityDescription(
                key="acid_dosing_select",
                name="Acid Dosing Hold",
                entity_registry_enabled_default=False,
            ),
        )

    @property
    def current_option(self) -> str | None:
        data = self.coordinator.data
        if data is None:
            return None
        if data.acid_dosing_state == "ResumeNow":
            return "Resume now"
        if data.acid_dosing_state == "OffIndefinitely":
            return "Off indefinitely"
        if data.acid_dosing_state == "OffForPeriod" and data.acid_dosing_hold_minutes is not None:
            for label, minutes in ACID_DOSING_MINUTES.items():
                if minutes == data.acid_dosing_hold_minutes:
                    return label
        return None

    async def async_select_option(self, option: str) -> None:
        client = self.coordinator.client
        if not client.data.connected:
            raise HomeAssistantError("Chlorinator cloud is not connected")
        if option == "Resume now":
            await client.enable_acid_dosing()
        elif option == "Off indefinitely":
            await client.disable_acid_dosing(0)
        else:
            minutes = ACID_DOSING_MINUTES.get(option)
            if minutes is None:
                raise ValueError(f"Invalid option: {option}")
            await client.disable_acid_dosing(minutes)
        self.coordinator.async_set_updated_data(client.data)
