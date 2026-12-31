# ==========================================
# STORAGE MANAGER
# SOURCE ADAPTERS
# ==========================================

from .common import (
    get_source_count,
    get_item_count,
    is_battery_charger,
    is_battery_item,
    is_drone_cargo,
    is_drone_docked_at_outpost,
    transfer_input,
)

from transport.drone.cargo import (
    count as drone_cargo_count,
    load as drone_cargo_load,
    unload as drone_cargo_unload,
)


RADIOACTIVE_ITEM_IDS = (
    "raw_uranium",
    "fuel_rod",
)


def make_drone_transfer_result(moved, requested):

    status = "ok" if moved == requested else "partial"

    return {
        "status": status,
        "moved": moved,
        "message": (
            "Drone cargo transfer completed"
            if status == "ok"
            else "Drone cargo transfer was partial"
        ),
    }


class CropAutomatorSourceAdapter:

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


class DroneCargoSourceAdapter:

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

            return False, "unsupported_source_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        if not equipment.is_plated():

            return False, "drone_not_plated", {
                "drone_id": equipment.id,
            }

        source_count = self.count(
            equipment,
            item_id,
            None
        )

        if source_count < quantity:

            return False, "insufficient_drone_cargo", {
                "source_count": source_count,
                "required": quantity,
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

        if properties is not None:
            return None, None

        if item_id not in RADIOACTIVE_ITEM_IDS:
            return None, None

        if not callable(getattr(destination, "material", None)):
            return None, None

        if not hasattr(destination, "outpost"):
            return None, None

        if not is_drone_docked_at_outpost(
            source,
            destination.outpost
        ):
            return None, None

        moved = drone_cargo_unload(
            source,
            item_id,
            quantity
        )

        return make_drone_transfer_result(
            moved,
            quantity
        ), None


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

        if callable(
            getattr(destination, "transfer_from_inventory", None)
        ):

            result = destination.transfer_from_inventory(
                item_id,
                quantity,
                properties,
                "exact"
            )

            return result, None

        result = source.transfer_to(
            destination_id,
            item_id,
            quantity,
            properties,
            "exact"
        )

        return result, None


class StorageBinSourceAdapter:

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

        if material != item_id:

            return False, "storage_bin_material_mismatch", {
                "material": material,
                "item_id": item_id,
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
                "item_id": item_id,
                "properties": properties,
            }

        return True, "ok", {
            "source_count": source_count,
            "material": material,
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

        if (
            callable(getattr(destination, "transfer_to", None))
            and callable(getattr(destination, "has_space", None))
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


class LeadCaskSourceAdapter:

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

        return equipment.count(item_id)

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

            return False, "unsupported_source_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        material = equipment.material()

        if material != item_id:

            return False, "lead_cask_material_mismatch", {
                "material": material,
                "requested_item": item_id,
            }

        source_count = self.count(
            equipment,
            item_id,
            None
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
                "item_id": item_id,
            }

        return True, "ok", {
            "source_count": source_count,
            "material": material,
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

        if item_id not in RADIOACTIVE_ITEM_IDS:
            return None, None

        # Lead Cask -> Drone Cargo
        if is_drone_cargo(destination):

            if not is_drone_docked_at_outpost(
                destination,
                source.outpost
            ):
                return None, None

            moved = drone_cargo_load(
                destination,
                item_id,
                quantity
            )

            return make_drone_transfer_result(
                moved,
                quantity
            ), None

        # Lead Cask -> machine InputSlot
        if not hasattr(destination, "input"):
            return None, None

        return transfer_input(
            destination.input,
            source.id,
            item_id,
            quantity,
            None
        )


class FeedMakerSourceAdapter:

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
                "item_id": item_id,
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

        if source.output.connected_id() != destination_id:
            return None, connection

        result = source.output.send(
            item_id,
            quantity,
            properties,
            "exact"
        )

        return result, connection


class FuelAssemblerSourceAdapter:

    name = "fuel_assembler"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and hasattr(equipment, "output")
            and callable(getattr(equipment, "get_output_count", None))
            and callable(getattr(equipment, "list_recipes", None))
            and callable(getattr(equipment, "get_recipe", None))
            and callable(getattr(equipment, "get_recipe_inputs", None))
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

        if item_id not in ("fuel_rod", "nuclear_battery"):

            return False, "unsupported_fuel_assembler_output", {
                "item_id": item_id,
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
                "item_id": item_id,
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

        if item_id not in ("fuel_rod", "nuclear_battery"):
            return None, None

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