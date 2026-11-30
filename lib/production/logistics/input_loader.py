# ==========================================
# PRODUCTION
# INPUT LOADER v1.0
#
# DESIGN:
# - Load recipe inputs from outpost inventory.
# - Validate material availability and input capacity.
# - Transfer required inputs without reservations.
# ==========================================

from storage.core.query import get_inventory_snapshot
from storage.logistics.transfer import execute_transfer


def _find_item_sources(equipment_list, item_id):

    sources = []

    for equipment in equipment_list:

        equipment_id = equipment.get("id")

        if not equipment_id:
            continue

        count = 0

        for stack in equipment.get("stacks", []):

            if stack.get("item_id") != item_id:
                continue

            if stack.get("properties") is not None:
                continue

            count += stack.get("count", 0)

        if count <= 0:
            continue

        sources.append({
            "id": equipment_id,
            "name": equipment.get("name", equipment_id),
            "type": equipment.get("type"),
            "count": count
        })

    return sources


def _transfer_succeeded(result, quantity):

    if not isinstance(result, dict):
        return False

    if not result.get("success"):
        return False

    if result.get("status") not in ("completed", "accepted"):
        return False

    moved = result.get("moved")

    if isinstance(moved, bool) or not isinstance(moved, int):
        return False

    return moved == quantity


def load_recipe_inputs(
    machine_id,
    outpost_id,
    recipe_inputs,
    batch_count,
    input_items,
    input_total,
    input_capacity
):

    if (
        isinstance(batch_count, bool)
        or not isinstance(batch_count, int)
        or batch_count <= 0
    ):
        return False, "Invalid batch count"

    if not isinstance(recipe_inputs, dict):
        return False, "Invalid recipe inputs"

    if not isinstance(input_items, dict):
        return False, "Invalid input item summary"

    if (
        isinstance(input_total, bool)
        or not isinstance(input_total, int)
        or input_total < 0
    ):
        return False, "Invalid input total"

    if (
        isinstance(input_capacity, bool)
        or not isinstance(input_capacity, int)
        or input_capacity < 0
    ):
        return False, "Invalid input capacity"

    snapshot = get_inventory_snapshot()

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success", False)
        or snapshot.get("errors")
    ):
        return False, "Inventory scan failed"

    equipment_list = [
        equipment
        for equipment in snapshot.get("equipment", [])
        if equipment.get("outpost_id") == outpost_id
    ]

    if not equipment_list:
        return False, "No equipment found in outpost"

    requirements = []
    total_missing = 0

    for item_id, required_per_batch in recipe_inputs.items():

        if (
            isinstance(required_per_batch, bool)
            or not isinstance(required_per_batch, int)
            or required_per_batch < 0
        ):
            return False, "Invalid recipe input quantity"

        required_total = required_per_batch * batch_count

        current = input_items.get(item_id, 0)

        if (
            isinstance(current, bool)
            or not isinstance(current, int)
            or current < 0
        ):
            return False, "Invalid current input quantity"

        missing = max(0, required_total - current)

        requirements.append({
            "item_id": item_id,
            "required": required_total,
            "current": current,
            "missing": missing
        })

        total_missing += missing

    source_map = {}

    for requirement in requirements:

        item_id = requirement["item_id"]
        missing = requirement["missing"]

        if missing <= 0:
            continue

        sources = _find_item_sources(
            equipment_list,
            item_id
        )

        available = sum(
            source["count"]
            for source in sources
        )

        if available < missing:

            print(
                "INPUT UNAVAILABLE:",
                item_id,
                "REQUIRED:",
                missing,
                "AVAILABLE:",
                available
            )

            return False, "Insufficient inventory: " + item_id

        source_map[item_id] = sources

    projected_input = input_total + total_missing

    if projected_input > input_capacity:

        print(
            "INPUT CAPACITY EXCEEDED:",
            "CURRENT:",
            input_total,
            "REQUIRED:",
            total_missing,
            "CAPACITY:",
            input_capacity
        )

        return False, "Input capacity exceeded"

    for requirement in requirements:

        item_id = requirement["item_id"]
        remaining = requirement["missing"]

        if remaining <= 0:
            continue

        for source in source_map.get(item_id, []):

            if remaining <= 0:
                break

            amount = min(
                remaining,
                source["count"]
            )

            result = execute_transfer(
                source["id"],
                machine_id,
                item_id,
                amount
            )

            if not _transfer_succeeded(result, amount):

                print(
                    "INPUT TRANSFER FAILED:",
                    item_id,
                    "SOURCE:",
                    source["id"],
                    "REQUESTED:",
                    amount,
                    "RESULT:",
                    result
                )

                return False, "Input transfer failed: " + item_id

            remaining -= amount

            print(
                "INPUT TRANSFERRED:",
                item_id,
                "SOURCE:",
                source["id"],
                "QUANTITY:",
                amount
            )

        if remaining > 0:

            print(
                "INPUT TRANSFER INCOMPLETE:",
                item_id,
                "REMAINING:",
                remaining
            )

            return False, "Input transfer incomplete: " + item_id

    return True, "Inputs loaded"