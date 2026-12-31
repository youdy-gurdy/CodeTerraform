# ==========================================
# STORAGE MANAGER
# DESTINATION ADAPTERS
# ==========================================

from .common import (
    SMELTER_INPUT_CAPACITY,
    DRONE_STATION_CAPACITIES,
    get_value,
    get_item_count,
    get_empty_charger_slots,
    is_battery_charger,
    is_battery_item,
    get_destination_count,
    is_drone_cargo,
    transfer_input,
)

from transport.drone.cargo import (
    count as drone_cargo_count,
    space_for as drone_cargo_space_for,
)


RADIOACTIVE_ITEM_IDS = (
    "raw_uranium",
    "fuel_rod",
)


CROP_AUTOMATOR_INPUT_SLOT_CAPACITY = 8


class CropAutomatorDestinationAdapter:

    name = "crop_automator"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "output")
            and callable(getattr(equipment, "harvest", None))
            and callable(getattr(equipment, "plant", None))
            and callable(getattr(equipment, "apply", None))
            and callable(getattr(equipment, "cell", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        try:

            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()
            input_stacks = equipment.input.stacks()

        except Exception as error:

            return False, "crop_automator_input_read_error", {
                "error": str(error),
                "item_id": item_id,
                "properties": properties,
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):

            return False, "invalid_input_buffer_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        destination_count = self.count(
            equipment,
            item_id,
            properties
        )

        available_space = input_capacity - input_count

        if available_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
                "properties": properties,
            }

        occupied_slots = 0
        matching_slot_exists = False

        for stack in input_stacks:

            if stack.count <= 0:
                continue

            occupied_slots += 1

            if (
                stack.id == item_id
                and stack.properties == properties
            ):
                matching_slot_exists = True

        if (
            not matching_slot_exists
            and occupied_slots >= CROP_AUTOMATOR_INPUT_SLOT_CAPACITY
        ):

            return False, "destination_slots_full", {
                "destination_count": destination_count,
                "slots_used": occupied_slots,
                "slot_capacity": CROP_AUTOMATOR_INPUT_SLOT_CAPACITY,
                "required": quantity,
                "item_id": item_id,
                "properties": properties,
            }

        return True, "ok", {
            "destination_count": destination_count,
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
            "slots_used": occupied_slots,
            "slot_capacity": CROP_AUTOMATOR_INPUT_SLOT_CAPACITY,
            "matching_slot_exists": matching_slot_exists,
        }


class SupplyDockDestinationAdapter:

    name = "supply_dock"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "current_order")
            and hasattr(equipment, "set_order")
        )

    def count(self, equipment, item_id, properties=None):

        return equipment.count(item_id)

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        order = equipment.current_order()

        if order is None:
            return False, "no_active_order", {}

        required = get_value(order, "requires", {}) or {}
        shipped = get_value(order, "shipped", {}) or {}

        dock_count = equipment.count(item_id)

        remaining = (
            required.get(item_id, 0)
            - shipped.get(item_id, 0)
            - dock_count
        )

        if required.get(item_id, 0) <= 0:

            return False, "order_item_not_required", {
                "item_id": item_id,
            }

        if remaining <= 0:

            return False, "order_fulfilled", {
                "required": required.get(item_id, 0),
                "shipped": shipped.get(item_id, 0),
                "dock_count": dock_count,
            }

        if quantity > remaining:

            return False, "quantity_exceeds_order", {
                "required": required.get(item_id, 0),
                "shipped": shipped.get(item_id, 0),
                "dock_count": dock_count,
                "remaining": remaining,
                "requested": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "required": required.get(item_id, 0),
            "shipped": shipped.get(item_id, 0),
            "dock_count": dock_count,
            "remaining": remaining,
            "properties": properties,
        }


class PioneerDestinationAdapter:

    name = "pioneer"

    def supports(self, equipment):

        return (
            hasattr(equipment, "cargo")
            and hasattr(equipment, "input")
            and hasattr(equipment, "battery")
        )

    def count(self, equipment, item_id, properties=None):

        return get_destination_count(
            equipment,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        cargo = equipment.cargo

        current_count = cargo.count()
        capacity = cargo.capacity()
        available = capacity - current_count

        if available < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": self.count(
                    equipment,
                    item_id,
                    properties
                ),
                "destination_capacity": capacity,
                "destination_space": available,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                properties
            ),
            "destination_capacity": capacity,
            "destination_space": available,
        }


class BatteryChargerDestinationAdapter:

    name = "battery_charger"

    def supports(self, equipment):

        return is_battery_charger(equipment)

    def count(self, equipment, item_id, properties=None):

        if not is_battery_item(item_id):
            return 0

        return get_item_count(
            equipment.output,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if not is_battery_item(item_id):

            return False, "unsupported_battery_item", {
                "item_id": item_id,
            }

        empty_slots = get_empty_charger_slots(equipment)

        if empty_slots < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": self.count(
                    equipment,
                    item_id,
                    properties
                ),
                "destination_capacity": equipment.get_slot_count(),
                "destination_space": empty_slots,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                properties
            ),
            "destination_capacity": equipment.get_slot_count(),
            "destination_space": empty_slots,
        }


class SmelterDestinationAdapter:

    name = "smelter"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "output")
            and hasattr(equipment, "get_input_count")
            and hasattr(equipment, "get_output_count")
            and hasattr(equipment, "get_recipe")
            and hasattr(equipment, "get_progress")
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if properties is not None:

            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        current_total = equipment.get_input_count()

        current_item_count = self.count(
            equipment,
            item_id
        )

        available_space = (
            SMELTER_INPUT_CAPACITY - current_total
        )

        if available_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": current_item_count,
                "input_count": current_total,
                "destination_capacity": SMELTER_INPUT_CAPACITY,
                "destination_space": available_space,
                "required": quantity,
            }

        for stack in equipment.input.stacks():

            if stack.count > 0 and stack.id != item_id:

                return False, "material_mismatch", {
                    "existing_item": stack.id,
                    "requested_item": item_id,
                }

            if stack.count > 0 and stack.properties is not None:

                return False, "material_properties_mismatch", {
                    "existing_item": stack.id,
                    "existing_properties": stack.properties,
                }

        return True, "ok", {
            "destination_count": current_item_count,
            "input_count": current_total,
            "destination_capacity": SMELTER_INPUT_CAPACITY,
            "destination_space": available_space,
        }


class FabricatorDestinationAdapter:

    name = "fabricator"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "output")
            and hasattr(equipment, "byproduct")
            and hasattr(equipment, "get_stockpile")
            and hasattr(equipment, "get_stockpile_used")
            and hasattr(equipment, "get_stockpile_capacity")
            and hasattr(equipment, "get_recipe_inputs")
        )

    def count(self, equipment, item_id, properties=None):

        if properties is not None:
            return 0

        stockpile = equipment.get_stockpile()

        return stockpile.get(item_id, 0)

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if properties is not None:

            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        stockpile = equipment.get_stockpile()

        current_item_count = stockpile.get(
            item_id,
            0
        )

        current_total = equipment.get_stockpile_used()
        capacity = equipment.get_stockpile_capacity()

        available_space = capacity - current_total

        if available_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": current_item_count,
                "stockpile_used": current_total,
                "destination_capacity": capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": current_item_count,
            "stockpile_used": current_total,
            "destination_capacity": capacity,
            "destination_space": available_space,
        }


class FeedMakerDestinationAdapter:

    name = "feed_maker"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "output")
            and callable(getattr(equipment, "list_recipes", None))
            and callable(getattr(equipment, "find_recipe", None))
            and callable(getattr(equipment, "get_recipe", None))
            and callable(getattr(equipment, "get_recipe_inputs", None))
            and callable(getattr(equipment, "get_stockpile", None))
            and callable(getattr(equipment, "get_stockpile_used", None))
            and callable(getattr(equipment, "get_stockpile_capacity", None))
        )

    def count(self, equipment, item_id, properties=None):

        if properties is not None:
            return 0

        stockpile = equipment.get_stockpile() or {}

        return stockpile.get(item_id, 0)

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if properties is not None:

            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        try:

            stockpile = equipment.get_stockpile() or {}
            current_total = equipment.get_stockpile_used()
            capacity = equipment.get_stockpile_capacity()

        except Exception as error:

            return False, "feed_maker_stockpile_read_error", {
                "error": str(error),
                "item_id": item_id,
            }

        current_item_count = stockpile.get(item_id, 0)

        if (
            not isinstance(current_total, int)
            or isinstance(current_total, bool)
            or not isinstance(capacity, int)
            or isinstance(capacity, bool)
            or current_total < 0
            or capacity < current_total
        ):

            return False, "invalid_feed_maker_stockpile_state", {
                "stockpile_used": current_total,
                "stockpile_capacity": capacity,
            }

        available_space = capacity - current_total

        if available_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": current_item_count,
                "stockpile_used": current_total,
                "destination_capacity": capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": current_item_count,
            "stockpile_used": current_total,
            "destination_capacity": capacity,
            "destination_space": available_space,
        }

    def transfer(
        self,
        source,
        destination,
        destination_id,
        item_id,
        quantity,
        properties=None
    ):

        if not hasattr(destination, "input"):
            return None, None

        return transfer_input(
            destination.input,
            source.id,
            item_id,
            quantity,
            properties
        )


class InventoryDestinationAdapter:

    name = "inventory"

    def supports(self, equipment):

        return (
            getattr(equipment, "id", None) == "inventory"
            and hasattr(equipment, "get_slots")
            and hasattr(equipment, "count")
            and hasattr(equipment, "space_for")
            and hasattr(equipment, "has_space")
            and not hasattr(equipment, "cargo")
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        destination_count = self.count(
            equipment,
            item_id,
            properties
        )

        destination_space = equipment.space_for(
            item_id,
            properties
        )

        if destination_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "destination_space": destination_space,
                "required": quantity,
                "properties": properties,
            }

        if not equipment.has_space(item_id):

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "destination_space": destination_space,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "destination_count": destination_count,
            "destination_space": destination_space,
        }




class StorageBinDestinationAdapter:

    name = "storage_bin"

    def supports(self, equipment):

        return (
            callable(getattr(equipment, "transfer_to", None))
            and callable(getattr(equipment, "get_material", None))
            and callable(getattr(equipment, "get_capacity", None))
            and callable(getattr(equipment, "space", None))
            and callable(getattr(equipment, "has_space", None))
            and callable(getattr(equipment, "stacks", None))
            and not hasattr(equipment, "slots")
            and not hasattr(equipment, "cargo")
        )

    def count(self, equipment, item_id, properties=None):

        total = 0

        for stack in equipment.stacks():

            if (
                stack.id == item_id
                and stack.properties == properties
            ):
                total += stack.count

        return total

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        material = equipment.get_material()

        if material not in ("", item_id):

            return False, "storage_bin_material_mismatch", {
                "material": material,
                "item_id": item_id,
            }

        try:
            destination_space = equipment.space()
            destination_capacity = equipment.get_capacity()
            has_space = equipment.has_space(quantity)

        except Exception as error:

            return False, "storage_bin_read_error", {
                "error": str(error),
                "item_id": item_id,
            }

        if (
            not isinstance(destination_space, int)
            or isinstance(destination_space, bool)
            or destination_space < quantity
            or not has_space
        ):

            return False, "destination_insufficient_space", {
                "destination_count": self.count(
                    equipment,
                    item_id,
                    properties
                ),
                "destination_capacity": destination_capacity,
                "destination_space": destination_space,
                "required": quantity,
                "material": material,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                properties
            ),
            "destination_capacity": destination_capacity,
            "destination_space": destination_space,
            "material": material,
        }


class WarehouseDestinationAdapter:

    name = "warehouse"

    def supports(self, equipment):

        return (
            hasattr(equipment, "transfer_to")
            and hasattr(equipment, "count")
            and hasattr(equipment, "has_space")
            and hasattr(equipment, "space_for")
            and hasattr(equipment, "slots")
            and not hasattr(equipment, "cargo")
            and not is_battery_charger(equipment)
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        destination_count = self.count(
            equipment,
            item_id,
            properties
        )

        destination_space = equipment.space_for(
            item_id,
            properties
        )

        if destination_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "destination_space": destination_space,
                "required": quantity,
                "properties": properties,
            }

        if not equipment.has_space(
            item_id,
            quantity,
            properties
        ):

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "destination_space": destination_space,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "destination_count": destination_count,
            "destination_space": destination_space,
        }


class DroneStationDestinationAdapter:

    name = "drone_station"

    def supports(self, equipment):

        return (
            getattr(equipment, "type_id", None) in (
                "drone_station",
                "drone_station_medium",
                "drone_station_large",
            )
            and hasattr(equipment, "input")
            and hasattr(equipment, "output")
            and callable(getattr(equipment, "slots_used", None))
            and callable(getattr(equipment, "slot_capacity", None))
        )

    def count(self, equipment, item_id, properties=None):

        if properties is not None:
            return 0

        return get_item_count(
            equipment.output,
            item_id,
            None
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if properties is not None:

            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        type_id = equipment.type_id

        capacity = DRONE_STATION_CAPACITIES.get(type_id)

        if capacity is None:

            return False, "unsupported_destination_type", {
                "type_id": type_id,
            }

        current_total = 0
        item_exists = False

        for stack in equipment.output.stacks():

            if stack.count <= 0:
                continue

            current_total += stack.count

            if stack.id == item_id:
                item_exists = True

            if stack.properties is not None:

                return False, "unsupported_destination_properties", {
                    "existing_item": stack.id,
                    "existing_properties": stack.properties,
                }

        available_space = capacity - current_total

        if available_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": self.count(
                    equipment,
                    item_id,
                    None
                ),
                "destination_capacity": capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        slots_used = equipment.slots_used()
        slot_capacity = equipment.slot_capacity()

        if (
            not item_exists
            and slots_used >= slot_capacity
        ):

            return False, "destination_slots_full", {
                "destination_count": self.count(
                    equipment,
                    item_id,
                    None
                ),
                "slots_used": slots_used,
                "slot_capacity": slot_capacity,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                None
            ),
            "destination_capacity": capacity,
            "destination_space": available_space,
            "slots_used": slots_used,
            "slot_capacity": slot_capacity,
        }


class WasteDisposalDestinationAdapter:

    name = "waste_disposal"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "set_mode")
            and hasattr(equipment, "set_enabled")
            and hasattr(equipment, "is_enabled")
            and hasattr(equipment, "mode")
            and hasattr(equipment, "status")
            and hasattr(equipment, "item_throughput")
        )

    def count(self, equipment, item_id, properties=None):

        if hasattr(equipment.input, "stacks"):

            return get_item_count(
                equipment.input,
                item_id,
                properties
            )

        return 0

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        selected_mode = equipment.mode()

        if selected_mode != "items":

            return False, "waste_disposal_mode_mismatch", {
                "mode": selected_mode,
                "required_mode": "items",
            }

        if not equipment.is_enabled():

            return False, "waste_disposal_disabled", {
                "status": equipment.status(),
            }

        return True, "ok", {
            "mode": selected_mode,
            "status": equipment.status(),
            "enabled": True,
        }

    def transfer(
        self,
        source,
        destination,
        destination_id,
        item_id,
        quantity,
        properties=None,
        local_input_slot=None
    ):

        if local_input_slot is None:
            return None, None

        return transfer_input(
            local_input_slot,
            source.id,
            item_id,
            quantity,
            properties
        )


class DispenserDestinationAdapter:

    name = "dispenser"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and callable(getattr(equipment, "buffer", None))
            and callable(getattr(equipment, "is_enabled", None))
            and callable(getattr(equipment, "is_active", None))
            and callable(getattr(equipment, "is_supplied", None))
            and callable(getattr(equipment, "status", None))
            and callable(getattr(equipment, "position", None))
            and callable(getattr(equipment, "tier", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if item_id != "salt":

            return False, "unsupported_dispenser_item", {
                "item_id": item_id,
                "required_item": "salt",
            }

        if properties is not None:

            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        try:

            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()

        except Exception as error:

            return False, "dispenser_input_read_error", {
                "error": str(error),
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):

            return False, "invalid_input_buffer_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        available_space = input_capacity - input_count

        if quantity > available_space:

            return False, "destination_insufficient_space", {
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                None
            ),
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
        }

    def transfer(
        self,
        source,
        destination,
        destination_id,
        item_id,
        quantity,
        properties=None,
        local_input_slot=None
    ):

        if local_input_slot is None:
            return None, None

        return transfer_input(
            local_input_slot,
            source.id,
            item_id,
            quantity,
            properties
        )


class EssenceLiquifierDestinationAdapter:

    name = "essence_liquifier"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and callable(getattr(equipment, "biome", None))
            and callable(getattr(equipment, "essence_rate", None))
            and callable(getattr(equipment, "yield_multiplier", None))
            and callable(getattr(equipment, "stall_reason", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        biome = equipment.biome()

        if not biome:

            return False, "no_biome", {
                "biome": biome,
                "item_id": item_id,
                "properties": properties,
            }

        input_count = 0

        for stack in equipment.input.stacks():

            if stack.count > 0:
                input_count += stack.count

        available_space = 50 - input_count

        if available_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": self.count(
                    equipment,
                    item_id,
                    properties
                ),
                "input_count": input_count,
                "destination_capacity": 50,
                "destination_space": available_space,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                properties
            ),
            "input_count": input_count,
            "destination_capacity": 50,
            "destination_space": available_space,
            "biome": biome,
        }


class TerraformerDestinationAdapter:

    name = "terraformer"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "water_in")
            and callable(getattr(equipment, "batch_requirements", None))
            and callable(getattr(equipment, "fertilizer_potency", None))
            and callable(getattr(equipment, "required_inputs", None))
            and callable(getattr(equipment, "batch_size", None))
            and callable(getattr(equipment, "set_enabled", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if properties is not None:

            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        if item_id in ("water", "water_tank"):

            return False, "fluid_input_required", {
                "item_id": item_id,
                "input": "water_in",
            }

        try:

            requirements = equipment.batch_requirements() or {}
            required_inputs = equipment.required_inputs() or []

            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()
            input_stacks = equipment.input.stacks()

        except Exception as error:

            return False, "terraformer_state_unavailable", {
                "error": str(error),
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):

            return False, "invalid_input_buffer_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        available_space = input_capacity - input_count

        if quantity > available_space:

            return False, "destination_insufficient_space", {
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        existing_count = self.count(
            equipment,
            item_id,
            None
        )

        fertilizer_potency = None

        if item_id == "forage":
            required = requirements.get("forage", 0)

        elif item_id == "salt":
            required = requirements.get("salt", 0)

        elif item_id == "growth_accelerant":
            required = requirements.get("growth_accelerant", 0)

        else:

            try:
                fertilizer_potency = equipment.fertilizer_potency(item_id)
            except ValueError:
                fertilizer_potency = None
            except Exception as error:
                return False, "fertilizer_check_failed", {
                    "item_id": item_id,
                    "error": str(error),
                }

            if fertilizer_potency is None:

                return False, "unsupported_terraformer_item", {
                    "item_id": item_id,
                    "required_inputs": required_inputs,
                }

            required = requirements.get("fertilizer_potency", 0)

        if (
            not isinstance(required, (int, float))
            or isinstance(required, bool)
            or required <= 0
        ):

            return False, "item_not_required", {
                "item_id": item_id,
                "requirements": requirements,
                "required_inputs": required_inputs,
            }

        if fertilizer_potency is not None:

            current_potency = 0

            for stack in input_stacks:

                try:
                    stack_potency = equipment.fertilizer_potency(stack.id)
                except ValueError:
                    continue

                current_potency += stack_potency * stack.count

            remaining_requirement = max(
                0,
                required - current_potency
            )

            supplied_potency = fertilizer_potency * quantity

            if supplied_potency > remaining_requirement:

                return False, "quantity_exceeds_fertilizer_requirement", {
                    "required_potency": required,
                    "current_potency": current_potency,
                    "remaining_potency": remaining_requirement,
                    "supplied_potency": supplied_potency,
                    "fertilizer_potency": fertilizer_potency,
                    "quantity": quantity,
                }

        else:

            remaining_requirement = max(
                0,
                required - existing_count
            )

            if quantity > remaining_requirement:

                return False, "quantity_exceeds_requirement", {
                    "item_id": item_id,
                    "required": required,
                    "existing": existing_count,
                    "remaining": remaining_requirement,
                    "requested": quantity,
                }

        return True, "ok", {
            "destination_count": existing_count,
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
            "requirements": requirements,
            "required_inputs": required_inputs,
            "remaining_requirement": remaining_requirement,
            "fertilizer_potency": fertilizer_potency,
        }

    def transfer(
        self,
        source,
        destination,
        destination_id,
        item_id,
        quantity,
        properties=None,
        local_input_slot=None
    ):

        if local_input_slot is None:
            return None, None

        return transfer_input(
            local_input_slot,
            source.id,
            item_id,
            quantity,
            properties
        )


class SeedMakerDestinationAdapter:

    name = "seed_maker"

    def supports(self, equipment):

        return (
            callable(getattr(equipment, "combine", None))
            and callable(getattr(equipment, "life_forms", None))
            and callable(getattr(equipment, "recipes", None))
            and callable(getattr(equipment, "is_running", None))
            and callable(getattr(equipment, "get_output_count", None))
            and hasattr(equipment, "input")
            and hasattr(equipment, "output")
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(equipment.input, item_id, properties)

    def validate(self, equipment, item_id, quantity, properties=None):

        if properties is not None:
            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        if quantity != 1:
            return False, "invalid_sample_quantity", {
                "requested": quantity,
                "required": 1,
            }

        if item_id not in equipment.life_forms():
            return False, "invalid_life_form", {"item_id": item_id}

        if equipment.is_running():
            return False, "seed_maker_running", {"item_id": item_id}

        output_count = equipment.get_output_count()

        if output_count > 0:
            return False, "seed_output_not_empty", {
                "output_count": output_count,
            }

        input_count = equipment.input.count()
        input_capacity = equipment.input.capacity()
        existing_types = []

        for stack in equipment.input.stacks():
            if stack.count > 0 and stack.id not in existing_types:
                existing_types.append(stack.id)

        if item_id in existing_types:
            return False, "duplicate_life_form", {
                "item_id": item_id,
                "existing_types": existing_types,
            }

        if len(existing_types) >= 3:
            return False, "seed_input_types_full", {
                "existing_types": existing_types,
                "maximum_types": 3,
            }

        available_space = input_capacity - input_count

        if available_space < quantity:
            return False, "destination_insufficient_space", {
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": self.count(equipment, item_id, None),
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
            "existing_types": existing_types,
        }


class BioLabDestinationAdapter:

    name = "bio_lab"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "specimen")
            and hasattr(equipment, "loaded_reagents")
            and callable(getattr(equipment, "take_from", None))
            and callable(getattr(equipment, "analyze", None))
            and callable(getattr(equipment, "load", None))
            and callable(getattr(equipment, "extract", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        try:

            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()
            input_stacks = equipment.input.stacks()

        except Exception as error:

            return False, "bio_lab_input_read_error", {
                "error": str(error),
                "item_id": item_id,
                "properties": properties,
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):

            return False, "invalid_input_buffer_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        available_space = input_capacity - input_count

        destination_count = self.count(
            equipment,
            item_id,
            properties
        )

        if available_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
                "properties": properties,
            }

        for stack in input_stacks:

            if stack.count <= 0:
                continue

            if stack.id != item_id:

                return False, "material_mismatch", {
                    "existing_item": stack.id,
                    "requested_item": item_id,
                }

        return True, "ok", {
            "destination_count": destination_count,
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
            "properties": properties,
        }


class BioExchangeDestinationAdapter:

    name = "bio_exchange"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and callable(getattr(equipment, "orders", None))
            and callable(getattr(equipment, "active_order", None))
            and callable(getattr(equipment, "set_order", None))
            and callable(getattr(equipment, "matches_order", None))
            and callable(getattr(equipment, "deliver", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        order = equipment.active_order()

        if order is None:

            return False, "no_active_bio_order", {}

        required = get_value(order, "requires", {}) or {}
        delivered = get_value(order, "delivered", {}) or {}
        in_transit = get_value(order, "in_transit", {}) or {}

        required_count = required.get(item_id, 0)
        delivered_count = delivered.get(item_id, 0)
        in_transit_count = in_transit.get(item_id, 0)

        remaining = max(
            0,
            required_count - delivered_count - in_transit_count
        )

        if required_count <= 0:

            return False, "fragment_not_required", {
                "order_id": get_value(order, "id"),
                "item_id": item_id,
            }

        if remaining <= 0:

            return False, "bio_order_fragment_fulfilled", {
                "order_id": get_value(order, "id"),
                "item_id": item_id,
                "required": required_count,
                "delivered": delivered_count,
                "in_transit": in_transit_count,
            }

        if quantity > remaining:

            return False, "quantity_exceeds_bio_order", {
                "order_id": get_value(order, "id"),
                "item_id": item_id,
                "remaining": remaining,
                "requested": quantity,
            }

        try:

            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()
            input_stacks = equipment.input.stacks()

        except Exception as error:

            return False, "bio_exchange_input_read_error", {
                "error": str(error),
                "order_id": get_value(order, "id"),
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):

            return False, "invalid_bio_exchange_input_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        available_space = input_capacity - input_count

        if quantity > available_space:

            return False, "destination_insufficient_space", {
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        for stack in input_stacks:

            if stack.count <= 0:
                continue

            if stack.id != item_id:

                return False, "bio_exchange_input_item_mismatch", {
                    "existing_item": stack.id,
                    "requested_item": item_id,
                }

            if not equipment.matches_order(
                stack.id,
                stack.properties
            ):

                return False, "bio_exchange_input_variant_mismatch", {
                    "existing_item": stack.id,
                    "existing_properties": stack.properties,
                }

        if not equipment.matches_order(
            item_id,
            properties
        ):

            return False, "sample_does_not_match_order", {
                "order_id": get_value(order, "id"),
                "item_id": item_id,
                "properties": properties,
            }

        return True, "ok", {
            "order_id": get_value(order, "id"),
            "required": required_count,
            "delivered": delivered_count,
            "in_transit": in_transit_count,
            "remaining": remaining,
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
            "properties": properties,
        }


class FuelAssemblerDestinationAdapter:

    name = "fuel_assembler"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "output")
            and callable(getattr(equipment, "list_recipes", None))
            and callable(getattr(equipment, "get_recipe", None))
            and callable(getattr(equipment, "get_recipe_inputs", None))
            and callable(getattr(equipment, "get_output_count", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if item_id not in ("raw_uranium", "lead_plate"):
            return False, "unsupported_fuel_assembler_item", {
                "item_id": item_id,
                "required_items": (
                    "raw_uranium",
                    "lead_plate",
                ),
            }

        if properties is not None:
            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        try:
            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()
        except Exception as error:
            return False, "fuel_assembler_input_read_error", {
                "error": str(error),
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):
            return False, "invalid_input_buffer_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        available_space = input_capacity - input_count

        if quantity > available_space:
            return False, "destination_insufficient_space", {
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                None
            ),
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
        }


class ReactorDestinationAdapter:

    name = "reactor"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "water_in")
            and callable(getattr(equipment, "set_heat", None))
            and callable(getattr(equipment, "heat", None))
            and callable(getattr(equipment, "temperature", None))
            and callable(getattr(equipment, "fuel_level", None))
            and callable(getattr(equipment, "power_output", None))
            and callable(getattr(equipment, "status", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if item_id != "fuel_rod":
            return False, "unsupported_reactor_item", {
                "item_id": item_id,
                "required_item": "fuel_rod",
            }

        if properties is not None:
            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        try:
            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()
        except Exception as error:
            return False, "reactor_input_read_error", {
                "error": str(error),
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):
            return False, "invalid_input_buffer_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        available_space = input_capacity - input_count

        if quantity > available_space:
            return False, "destination_insufficient_space", {
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                None
            ),
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
        }

    def transfer(
        self,
        source,
        destination,
        destination_id,
        item_id,
        quantity,
        properties=None,
        local_input_slot=None
    ):

        if local_input_slot is None:
            return None, None

        if item_id != "fuel_rod":
            return None, None

        return transfer_input(
            local_input_slot,
            source.id,
            item_id,
            quantity,
            properties
        )


class DroneCargoDestinationAdapter:

    name = "drone_cargo"

    def supports(self, equipment):

        return is_drone_cargo(equipment)

    def count(self, equipment, item_id, properties=None):

        if properties is not None:
            return 0

        if item_id not in RADIOACTIVE_ITEM_IDS:
            return 0

        return drone_cargo_count(
            equipment,
            item_id
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if item_id not in RADIOACTIVE_ITEM_IDS:
            return False, "unsupported_radioactive_item", {
                "item_id": item_id,
            }

        if properties is not None:
            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        if not equipment.is_plated():
            return False, "drone_not_plated", {
                "drone_id": getattr(equipment, "id", None),
            }

        try:
            destination_count = drone_cargo_count(
                equipment,
                item_id
            )
            destination_space = drone_cargo_space_for(
                equipment,
                item_id
            )
        except Exception as error:
            return False, "drone_cargo_read_error", {
                "error": str(error),
                "item_id": item_id,
            }

        if destination_space < quantity:
            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "destination_space": destination_space,
                "required": quantity,
                "item_id": item_id,
            }

        return True, "ok", {
            "destination_count": destination_count,
            "destination_space": destination_space,
            "item_id": item_id,
        }


class LeadCaskDestinationAdapter:

    name = "lead_cask"

    def supports(self, equipment):

        return (
            callable(getattr(equipment, "material", None))
            and callable(getattr(equipment, "count", None))
            and callable(getattr(equipment, "capacity", None))
            and callable(getattr(equipment, "transfer_to", None))
            and hasattr(equipment, "outpost")
        )

    def count(self, equipment, item_id, properties=None):

        if properties is not None:
            return 0

        if item_id not in RADIOACTIVE_ITEM_IDS:
            return 0

        if equipment.material() not in ("", item_id):
            return 0

        return equipment.count(item_id)

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if item_id not in RADIOACTIVE_ITEM_IDS:
            return False, "unsupported_lead_cask_item", {
                "item_id": item_id,
                "required_items": RADIOACTIVE_ITEM_IDS,
            }

        if properties is not None:
            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        material = equipment.material()

        if material not in ("", item_id):
            return False, "lead_cask_material_mismatch", {
                "material": material,
                "item_id": item_id,
            }

        current_count = equipment.count(item_id)
        capacity = equipment.capacity()
        available_space = capacity - current_count

        if available_space < quantity:
            return False, "destination_insufficient_space", {
                "destination_count": current_count,
                "destination_capacity": capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": current_count,
            "destination_capacity": capacity,
            "destination_space": available_space,
            "material": material,
        }


class LightningRodDestinationAdapter:

    name = "lightning_rod"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and callable(getattr(equipment, "bank", None))
            and callable(getattr(equipment, "capacity", None))
            and callable(getattr(equipment, "integrity", None))
            and callable(getattr(equipment, "emergency", None))
            and callable(getattr(equipment, "set_emergency", None))
            and callable(getattr(equipment, "repair", None))
            and callable(getattr(equipment, "last_strike", None))
        )

    def count(self, equipment, item_id, properties=None):

        if item_id != "storm_glass" or properties is not None:
            return 0

        return get_item_count(
            equipment.input,
            item_id,
            None
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if item_id != "storm_glass":

            return False, "unsupported_lightning_rod_item", {
                "item_id": item_id,
                "required_item": "storm_glass",
            }

        if properties is not None:

            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        try:

            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()

        except Exception as error:

            return False, "lightning_rod_input_read_error", {
                "error": str(error),
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):

            return False, "invalid_input_buffer_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        available_space = input_capacity - input_count

        if available_space < quantity:

            return False, "destination_insufficient_space", {
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id,
                None
            ),
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
        }