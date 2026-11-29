# ==========================================
# STORAGE MANAGER
# DESTINATION MANAGER v1.0
#
# DESIGN:
# - Allocate item destinations within an outpost.
# - Prioritize existing material locations and warehouses.
# - Support multiple destination requests without reservations.
# ==========================================

from .query import get_inventory_snapshot


def normalize_requests(items):

    requests = {}
    order = []

    for item in items:

        item_id = item["item_id"]
        quantity = item["quantity"]

        if item_id not in requests:
            requests[item_id] = 0
            order.append(item_id)

        requests[item_id] += quantity

    return [
        {
            "item_id": item_id,
            "quantity": requests[item_id]
        }
        for item_id in order
    ]


def allocate_destinations(equipment_list, requests):

    results = []

    used_equipment = set()

    item_locations = {}

    warehouse_empty_slots = {}
    warehouse_material_spaces = {}

    for equipment in equipment_list:

        equipment_id = equipment["id"]

        if equipment["type"] == "warehouse":

            warehouse_empty_slots[equipment_id] = (
                equipment.get("empty_slots", 0)
            )

            warehouse_material_spaces[equipment_id] = dict(
                equipment.get("material_spaces", {})
            )

        for stack in equipment["stacks"]:

            item_id = stack["item_id"]

            if not item_id:
                continue

            if stack.get("properties") is not None:
                continue

            if item_id not in item_locations:
                item_locations[item_id] = []

            if equipment_id not in item_locations[item_id]:
                item_locations[item_id].append(equipment_id)

    for request in requests:

        item_id = request["item_id"]
        quantity = request["quantity"]

        allocated = 0
        destination = None
        reason = ""

        existing_locations = item_locations.get(item_id, [])

        if len(existing_locations) > 1:

            reason = "Item exists in multiple storage locations"

        elif len(existing_locations) == 1:

            equipment_id = existing_locations[0]

            target = next(
                (
                    equipment
                    for equipment in equipment_list
                    if equipment["id"] == equipment_id
                ),
                None
            )

            if target is None:

                reason = "Existing storage equipment not found"

            elif equipment_id in used_equipment:

                reason = "Storage equipment already used"

            elif target["type"] == "warehouse":

                available_existing = (
                    warehouse_material_spaces[equipment_id].get(
                        item_id,
                        0
                    )
                )

                slot_capacity = target["slot_capacity"]

                available_empty = (
                    warehouse_empty_slots[equipment_id]
                    * slot_capacity
                )

                available_space = (
                    available_existing + available_empty
                )

                if available_space <= 0:

                    reason = "Warehouse has no compatible space"

                else:

                    allocated = min(
                        quantity,
                        available_space
                    )

                    extra_space = max(
                        0,
                        allocated - available_existing
                    )

                    slots_used = (
                        extra_space + slot_capacity - 1
                    ) // slot_capacity

                    warehouse_empty_slots[equipment_id] -= slots_used

                    remaining_space = (
                        available_existing
                        + slots_used * slot_capacity
                        - allocated
                    )

                    warehouse_material_spaces[equipment_id][item_id] = (
                        remaining_space
                    )

                    destination = {
                        "equipment_id": equipment_id,
                        "equipment_name": target["name"],
                        "equipment_type": "warehouse",
                        "quantity": allocated,
                        "slot_count": slots_used
                    }

                    reason = "Existing warehouse material slots"

            else:

                available_space = target["space"]

                if available_space <= 0:

                    reason = "Existing Storage Bin is full"

                else:

                    allocated = min(
                        quantity,
                        available_space
                    )

                    destination = {
                        "equipment_id": equipment_id,
                        "equipment_name": target["name"],
                        "equipment_type": "storage_bin",
                        "quantity": allocated,
                        "slot_count": 1
                    }

                    used_equipment.add(equipment_id)

                    reason = "Existing Storage Bin"

        else:

            for equipment in equipment_list:

                if equipment["type"] != "warehouse":
                    continue

                equipment_id = equipment["id"]

                if equipment_id in used_equipment:
                    continue

                empty_slots = warehouse_empty_slots.get(
                    equipment_id,
                    0
                )

                slot_capacity = equipment["slot_capacity"]

                if empty_slots <= 0 or slot_capacity <= 0:
                    continue

                available_space = (
                    empty_slots * slot_capacity
                )

                allocated = min(
                    quantity,
                    available_space
                )

                slots_used = (
                    allocated + slot_capacity - 1
                ) // slot_capacity

                warehouse_empty_slots[equipment_id] -= slots_used

                destination = {
                    "equipment_id": equipment_id,
                    "equipment_name": equipment["name"],
                    "equipment_type": "warehouse",
                    "quantity": allocated,
                    "slot_count": slots_used
                }

                reason = "Empty Warehouse Slots"

                break

            if destination is None:

                for equipment in equipment_list:

                    if equipment["type"] != "storage_bin":
                        continue

                    equipment_id = equipment["id"]

                    if (
                        not equipment["is_empty"]
                        or equipment_id in used_equipment
                    ):
                        continue

                    available_space = equipment["space"]

                    if available_space <= 0:
                        continue

                    allocated = min(
                        quantity,
                        available_space
                    )

                    destination = {
                        "equipment_id": equipment_id,
                        "equipment_name": equipment["name"],
                        "equipment_type": "storage_bin",
                        "quantity": allocated,
                        "slot_count": 1
                    }

                    used_equipment.add(equipment_id)

                    reason = "Empty Storage Bin"

                    break

            if destination is None:
                reason = "No available storage slots"

        unallocated = quantity - allocated

        results.append({
            "item_id": item_id,
            "requested": quantity,
            "allocated": allocated,
            "unallocated": unallocated,
            "success": allocated > 0,
            "reason": reason,
            "destinations": (
                [destination]
                if destination is not None
                else []
            )
        })

    return results


def get_destinations(outpost_id, items):

    snapshot = get_inventory_snapshot()

    if not snapshot.get("success", False) or snapshot.get("errors"):

        return {
            "success": False,
            "reason": "Inventory scan failed",
            "items": [],
            "scan_errors": snapshot.get("errors", [])
        }

    known_outposts = snapshot.get("discovered_outposts", [])

    if outpost_id not in known_outposts:

        return {
            "success": False,
            "reason": "Outpost not found",
            "items": [],
            "scan_errors": []
        }

    equipment_list = [
        equipment
        for equipment in snapshot.get("equipment", [])
        if equipment.get("outpost_id") == outpost_id
    ]

    requests = normalize_requests(items)

    results = allocate_destinations(
        equipment_list,
        requests
    )

    success = all(
        item["unallocated"] == 0
        for item in results
    )

    return {
        "success": success,
        "reason": (
            "All destination capacity allocated"
            if success
            else "Some items remain unallocated"
        ),
        "outpost_id": outpost_id,
        "items": results
    }


def get_destination(outpost_id, item_id, quantity):

    result = get_destinations(
        outpost_id,
        [
            {
                "item_id": item_id,
                "quantity": quantity
            }
        ]
    )

    item_result = (
        result["items"][0]
        if result.get("items")
        else None
    )

    return {
        "success": result["success"],
        "outpost_id": outpost_id,
        "item_id": item_id,
        "requested": quantity,
        "allocated": (
            item_result["allocated"]
            if item_result else 0
        ),
        "unallocated": (
            item_result["unallocated"]
            if item_result else quantity
        ),
        "reason": (
            item_result["reason"]
            if item_result else result["reason"]
        ),
        "destinations": (
            item_result["destinations"]
            if item_result else []
        )
    }
