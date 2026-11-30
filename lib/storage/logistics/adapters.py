# ==========================================
# STORAGE MANAGER
# TRANSFER ADAPTERS v1.1
#
# DESIGN:
# - Provide source and destination adapters for logistics equipment.
# - Validate physical inventory and destination capacity.
# - Verify InputSlot connections and retry busy transfers.
# - Accumulate partial transfer results.
# - Operate without reservations.
# ==========================================

SMELTER_INPUT_CAPACITY = 50

INPUT_BUSY_MAX_WAIT = 60
INPUT_BUSY_RETRY_INTERVAL = 2


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_item_count(container, item_id):

    total = 0

    for stack in container.stacks():

        if stack.id == item_id:
            total += stack.count

    return total


def get_source_count(source, item_id):

    if hasattr(source, "cargo"):
        return get_item_count(source.cargo, item_id)

    return source.count(item_id)


def get_destination_count(destination, item_id):

    if hasattr(destination, "cargo"):
        return get_item_count(destination.cargo, item_id)

    return destination.count(item_id)


class PioneerSourceAdapter:

    name = "pioneer"

    def supports(self, equipment):

        return (
            hasattr(equipment, "cargo")
            and hasattr(equipment, "output")
        )

    def count(self, equipment, item_id):

        return get_source_count(equipment, item_id)

    def validate(self, equipment, item_id, quantity):

        source_count = self.count(equipment, item_id)

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
            }

        for stack in equipment.cargo.stacks():

            if stack.id == item_id and stack.properties:

                return False, "unsupported_properties", {
                    "item_id": item_id,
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
        quantity
    ):

        connection = source.output.connect(destination_id)

        if connection.status != "ok":
            return None, connection

        result = source.output.send(
            item_id,
            quantity,
            None,
            "exact"
        )

        return result, connection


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

    def count(self, equipment, item_id):

        return get_item_count(
            equipment.output,
            item_id
        )

    def validate(self, equipment, item_id, quantity):

        source_count = self.count(equipment, item_id)

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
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
        quantity
    ):

        connection = source.output.connect(destination_id)

        if connection.status != "ok":
            return None, connection

        connected_id = source.output.connected_id()

        if connected_id != destination_id:
            return None, None

        result = source.output.send(
            item_id,
            quantity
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

    def count(self, equipment, item_id):

        return get_item_count(
            equipment.output,
            item_id
        )

    def validate(self, equipment, item_id, quantity):

        source_count = self.count(
            equipment,
            item_id
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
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
        quantity
    ):

        connection = source.output.connect(
            destination_id
        )

        if connection.status != "ok":
            return None, connection

        connected_id = source.output.connected_id()

        if connected_id != destination_id:
            return None, None

        result = source.output.send(
            item_id,
            quantity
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
            and not hasattr(equipment, "cargo")
        )

    def count(self, equipment, item_id):

        return equipment.count(item_id)

    def validate(self, equipment, item_id, quantity):

        source_count = self.count(
            equipment,
            item_id
        )

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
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
        quantity
    ):

        if not hasattr(destination, "input"):
            return None, None

        connection = destination.input.connect(
            source.id
        )

        if connection.status != "ok":
            return None, connection

        connected_id = destination.input.connected_id()

        if connected_id != source.id:
            return None, connection

        remaining = quantity
        total_moved = 0
        elapsed = 0
        last_result = None

        while remaining > 0:

            result = destination.input.take(
                item_id,
                remaining,
                None,
                "any"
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

            total_moved += moved
            remaining -= moved

            if status == "ok":

                if remaining != 0:
                    return result, connection

                return result, connection

            if status == "partial":
                return result, connection

            return result, connection

        return last_result, connection


class WarehouseSourceAdapter:

    name = "warehouse"

    def supports(self, equipment):

        return (
            hasattr(equipment, "transfer_to")
            and hasattr(equipment, "count")
            and hasattr(equipment, "space_for")
            and hasattr(equipment, "slots")
            and not hasattr(equipment, "cargo")
        )

    def count(self, equipment, item_id):

        return equipment.count(item_id)

    def validate(self, equipment, item_id, quantity):

        source_count = self.count(equipment, item_id)

        if source_count < quantity:

            return False, "insufficient_stock", {
                "source_count": source_count,
                "required": quantity,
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
        quantity
    ):

        if (
            hasattr(destination, "transfer_to")
            and hasattr(destination, "has_space")
            and not hasattr(destination, "cargo")
        ):

            result = source.transfer_to(
                destination_id,
                item_id,
                quantity,
                None,
                "exact"
            )

            return result, None

        if hasattr(destination, "input"):

            connection = destination.input.connect(
                source.id
            )

            if connection.status != "ok":
                return None, connection

            connected_id = destination.input.connected_id()

            if connected_id != source.id:
                return None, connection

            remaining = quantity
            total_moved = 0
            elapsed = 0
            last_result = None

            while remaining > 0:

                result = destination.input.take(
                    item_id,
                    remaining,
                    None,
                    "any"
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

                total_moved += moved
                remaining -= moved

                if status == "ok":

                    if remaining != 0:
                        return result, connection

                    return result, connection

                if status == "partial":
                    return result, connection

                return result, connection

            return last_result, connection

        return None, None


SOURCE_ADAPTERS = [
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

    def count(self, equipment, item_id):

        return equipment.count(item_id)

    def validate(self, equipment, item_id, quantity):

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
            }

        return True, "ok", {
            "required": required.get(item_id, 0),
            "shipped": shipped.get(item_id, 0),
            "dock_count": dock_count,
            "remaining": remaining,
        }


class PioneerDestinationAdapter:

    name = "pioneer"

    def supports(self, equipment):

        return (
            hasattr(equipment, "cargo")
            and hasattr(equipment, "input")
            and hasattr(equipment, "battery")
        )

    def count(self, equipment, item_id):

        return get_destination_count(
            equipment,
            item_id
        )

    def validate(self, equipment, item_id, quantity):

        cargo = equipment.cargo

        current_count = cargo.count()
        capacity = cargo.capacity()
        available = capacity - current_count

        if available < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": self.count(
                    equipment,
                    item_id
                ),
                "destination_capacity": capacity,
                "destination_space": available,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": self.count(
                equipment,
                item_id
            ),
            "destination_capacity": capacity,
            "destination_space": available,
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

    def count(self, equipment, item_id):

        return get_item_count(
            equipment.input,
            item_id
        )

    def validate(self, equipment, item_id, quantity):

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

    def count(self, equipment, item_id):

        stockpile = equipment.get_stockpile()

        return stockpile.get(item_id, 0)

    def validate(self, equipment, item_id, quantity):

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

    def count(self, equipment, item_id):

        return equipment.count(item_id)

    def validate(self, equipment, item_id, quantity):

        destination_count = self.count(
            equipment,
            item_id
        )

        destination_space = equipment.space_for(
            item_id
        )

        if destination_space < quantity:

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "destination_space": destination_space,
                "required": quantity,
            }

        if not equipment.has_space(item_id):

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "destination_space": destination_space,
                "required": quantity,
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
        )

    def count(self, equipment, item_id):

        return equipment.count(item_id)

    def validate(self, equipment, item_id, quantity):

        destination_count = equipment.count(item_id)
        destination_space = equipment.space_for(item_id)

        if not equipment.has_space(item_id, quantity):

            return False, "destination_insufficient_space", {
                "destination_count": destination_count,
                "destination_space": destination_space,
                "required": quantity,
            }

        return True, "ok", {
            "destination_count": destination_count,
            "destination_space": destination_space,
        }


DESTINATION_ADAPTERS = [
    SupplyDockDestinationAdapter(),
    PioneerDestinationAdapter(),
    SmelterDestinationAdapter(),
    FabricatorDestinationAdapter(),
    InventoryDestinationAdapter(),
    WarehouseDestinationAdapter(),
]


def get_destination_adapter(equipment):

    for adapter in DESTINATION_ADAPTERS:

        if adapter.supports(equipment):
            return adapter

    return None
