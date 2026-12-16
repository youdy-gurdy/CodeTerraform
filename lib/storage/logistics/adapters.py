# ==========================================
# STORAGE MANAGER
# TRANSFER ADAPTERS v2.0
#
# DESIGN:
# - Transfer exact item variants across supported equipment.
# - Preserve item properties through source and destination APIs.
# - Validate destination-specific requirements before transfer.
# - Verify InputSlot connections and retry busy transfers.
# ==========================================

SMELTER_INPUT_CAPACITY = 50

INPUT_BUSY_MAX_WAIT = 60
INPUT_BUSY_RETRY_INTERVAL = 2

BATTERY_ITEM_IDS = (
    "portable_battery",
    "large_portable_battery",
)

DRONE_STATION_CAPACITIES = {
    "drone_station": 50,
    "drone_station_medium": 100,
    "drone_station_large": 200,
}


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_stack_properties(stack):

    return getattr(stack, "properties", None)


def stack_matches(stack, item_id, properties):

    if stack.id != item_id:
        return False

    if properties is None:
        return True

    return get_stack_properties(stack) == properties


def get_item_count(container, item_id, properties=None):

    total = 0

    for stack in container.stacks():

        if stack_matches(stack, item_id, properties):
            total += stack.count

    return total


def get_source_count(source, item_id, properties=None):

    if hasattr(source, "cargo"):

        return get_item_count(
            source.cargo,
            item_id,
            properties
        )

    if hasattr(source, "stacks"):

        return get_item_count(
            source,
            item_id,
            properties
        )

    return source.count(item_id)


def get_destination_count(
    destination,
    item_id,
    properties=None
):

    if hasattr(destination, "cargo"):

        return get_item_count(
            destination.cargo,
            item_id,
            properties
        )

    if hasattr(destination, "stacks"):

        return get_item_count(
            destination,
            item_id,
            properties
        )

    return destination.count(item_id)


def is_battery_charger(equipment):

    return (
        hasattr(equipment, "slots")
        and hasattr(equipment, "charge")
        and hasattr(equipment, "get_slot_count")
        and hasattr(equipment, "get_bay_count")
        and hasattr(equipment, "input")
        and hasattr(equipment, "output")
    )


def is_battery_item(item_id):

    return item_id in BATTERY_ITEM_IDS


def get_empty_charger_slots(charger):

    empty_slots = 0

    for slot in charger.slots():

        item_id = get_value(slot, "item_id", "")

        if not item_id:
            empty_slots += 1

    return empty_slots


def transfer_input(
    input_slot,
    source_id,
    item_id,
    quantity,
    properties=None
):

    connection = input_slot.connect(source_id)

    if connection.status != "ok":
        return None, connection

    connected_id = input_slot.connected_id()

    if connected_id != source_id:
        return None, connection

    remaining = quantity
    elapsed = 0
    last_result = None

    while remaining > 0:

        result = input_slot.take(
            item_id,
            remaining,
            properties,
            "exact"
        )

        last_result = result

        status = result.status
        moved = result.moved

        if status == "busy":

            if elapsed >= INPUT_BUSY_MAX_WAIT:
                return result, connection

            wait_time = min(
                INPUT_BUSY_RETRY_INTERVAL,
                INPUT_BUSY_MAX_WAIT - elapsed
            )

            sleep(wait_time)
            elapsed += wait_time

            continue

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > remaining
        ):
            return result, connection

        remaining -= moved

        if status == "ok":
            return result, connection

        if status == "partial":
            return result, connection

        return result, connection

    return last_result, connection


class PioneerSourceAdapter:

    name = "pioneer"

    def supports(self, equipment):

        return (
            hasattr(equipment, "cargo")
            and hasattr(equipment, "output")
        )

    def count(self, equipment, item_id, properties=None):

        return get_source_count(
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

        source_count = self.count(
            equipment,
            item_id,
            properties
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "source_count": source_count,
            "properties": properties,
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

        connection = source.output.connect(destination_id)

        if connection.status != "ok":
            return None, connection

        connected_id = source.output.connected_id()

        if connected_id != destination_id:
            return None, connection

        result = source.output.send(
            item_id,
            quantity,
            properties,
            "exact"
        )

        return result, connection


class DroneStationSourceAdapter:

    name = "drone_station"

    def supports(self, equipment):

        return (
            getattr(equipment, "type_id", None) in (
                "drone_station",
                "drone_station_large",
            )
            and hasattr(equipment, "output")
        )

    def count(self, equipment, item_id, properties=None):

        if properties is not None:
            return 0

        total = 0

        for stack in equipment.output.stacks():

            if (
                stack.id == item_id
                and stack.properties is None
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

        if properties is not None:

            return False, "unsupported_source_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        for stack in equipment.output.stacks():

            if (
                stack.id == item_id
                and stack.count > 0
                and stack.properties is not None
            ):

                return False, "ambiguous_source_properties", {
                    "item_id": item_id,
                    "properties": stack.properties,
                }

        source_count = self.count(
            equipment,
            item_id,
            properties
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
                "properties": None,
            }

        return True, "ok", {
            "source_count": source_count,
            "properties": None,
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

        if properties is not None:
            return None, None

        connection = source.output.connect(destination_id)

        if connection.status != "ok":
            return None, connection

        if source.output.connected_id() != destination_id:
            return None, connection

        result = source.output.send(
            item_id,
            quantity
        )

        return result, connection


class BatteryChargerSourceAdapter(PioneerSourceAdapter):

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

        return super().validate(
            equipment,
            item_id,
            quantity,
            properties
        )


class SmelterSourceAdapter:

    name = "smelter"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "output")
            and hasattr(equipment, "get_output_count")
            and hasattr(equipment, "get_input_count")
            and hasattr(equipment, "get_progress")
        )

    def count(self, equipment, item_id, properties=None):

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

        source_count = self.count(
            equipment,
            item_id,
            properties
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "source_count": source_count,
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

        connection = source.output.connect(destination_id)

        if connection.status != "ok":
            return None, connection

        if source.output.connected_id() != destination_id:
            return None, connection

        result = source.output.send(
            item_id,
            quantity,
            properties,
            "exact"
        )

        return result, connection


class FabricatorSourceAdapter:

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

        source_count = self.count(
            equipment,
            item_id,
            properties
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "source_count": source_count,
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

        connection = source.output.connect(destination_id)

        if connection.status != "ok":
            return None, connection

        if source.output.connected_id() != destination_id:
            return None, connection

        result = source.output.send(
            item_id,
            quantity,
            properties,
            "exact"
        )

        return result, connection


class InventorySourceAdapter:

    name = "inventory"

    def supports(self, equipment):

        return (
            getattr(equipment, "id", None) == "inventory"
            and hasattr(equipment, "get_slots")
            and hasattr(equipment, "count")
            and hasattr(equipment, "space_for")
            and hasattr(equipment, "transfer_to")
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

        source_count = self.count(
            equipment,
            item_id,
            properties
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "source_count": source_count,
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

        if hasattr(destination, "input"):

            return transfer_input(
                destination.input,
                source.id,
                item_id,
                quantity,
                properties
            )

        result = source.transfer_to(
            destination_id,
            item_id,
            quantity,
            properties,
            "exact"
        )

        return result, None


class WarehouseSourceAdapter:

    name = "warehouse"

    def supports(self, equipment):

        return (
            hasattr(equipment, "transfer_to")
            and hasattr(equipment, "count")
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

        source_count = self.count(
            equipment,
            item_id,
            properties
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
                "properties": properties,
            }

        return True, "ok", {
            "source_count": source_count,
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

        if (
            hasattr(destination, "transfer_to")
            and hasattr(destination, "has_space")
            and not hasattr(destination, "cargo")
            and not is_battery_charger(destination)
        ):

            result = source.transfer_to(
                destination_id,
                item_id,
                quantity,
                properties,
                "exact"
            )

            return result, None

        if hasattr(destination, "input"):

            return transfer_input(
                destination.input,
                source.id,
                item_id,
                quantity,
                properties
            )

        return None, None



class SeedMakerSourceAdapter:

    name = "seed_maker"

    def supports(self, equipment):

        return (
            callable(getattr(equipment, "combine", None))
            and callable(getattr(equipment, "life_forms", None))
            and callable(getattr(equipment, "recipes", None))
            and hasattr(equipment, "output")
        )

    def count(self, equipment, item_id, properties=None):

        if properties is not None:
            return 0

        return get_item_count(equipment.output, item_id, None)

    def validate(self, equipment, item_id, quantity, properties=None):

        if properties is not None:
            return False, "unsupported_source_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        if quantity != 1:
            return False, "invalid_seed_quantity", {
                "requested": quantity,
                "required": 1,
            }

        source_count = self.count(equipment, item_id, None)

        if source_count < 1:
            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": 1,
                "item_id": item_id,
            }

        return True, "ok", {
            "source_count": source_count,
            "properties": None,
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

        if properties is not None or quantity != 1:
            return None, None

        connection = source.output.connect(destination_id)

        if connection.status != "ok":
            return None, connection

        if source.output.connected_id() != destination_id:
            return None, connection

        result = source.output.send(item_id, 1, None, "exact")

        return result, connection


SOURCE_ADAPTERS = [
    SeedMakerSourceAdapter(),
    BatteryChargerSourceAdapter(),
    DroneStationSourceAdapter(),
    PioneerSourceAdapter(),
    SmelterSourceAdapter(),
    FabricatorSourceAdapter(),
    InventorySourceAdapter(),
    WarehouseSourceAdapter(),
]


def get_source_adapter(equipment):

    for adapter in SOURCE_ADAPTERS:

        if adapter.supports(equipment):
            return adapter

    return None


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


DESTINATION_ADAPTERS = [
    TerraformerDestinationAdapter(),
    SeedMakerDestinationAdapter(),
    WasteDisposalDestinationAdapter(),
    EssenceLiquifierDestinationAdapter(),
    SupplyDockDestinationAdapter(),
    BatteryChargerDestinationAdapter(),
    PioneerDestinationAdapter(),
    SmelterDestinationAdapter(),
    FabricatorDestinationAdapter(),
    InventoryDestinationAdapter(),
    DroneStationDestinationAdapter(),
    WarehouseDestinationAdapter(),
]


def get_destination_adapter(equipment):

    for adapter in DESTINATION_ADAPTERS:

        if adapter.supports(equipment):
            return adapter

    return None