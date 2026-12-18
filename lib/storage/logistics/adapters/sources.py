# ==========================================
# STORAGE MANAGER
# SOURCE ADAPTERS
# ==========================================

from .common import (
    get_source_count,
    get_item_count,
    is_battery_charger,
    is_battery_item,
    transfer_input,
)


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
