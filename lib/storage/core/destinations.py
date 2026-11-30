# ==========================================
# STORAGE MANAGER
# DESTINATION MANAGER v1.1
#
# DESIGN:
# - Allocate item destinations within an outpost.
# - Prioritize existing material slots.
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

    duplicate_material_slots = {}

    for equipment in equipment_list:

        equipment_id = equipment["id"]

        if equipment["type"] == "warehouse":

            warehouse_empty_slots[equipment_id] = (
                equipment.get("empty_slots", 0)
            )

        for stack in equipment.get("stacks", []):

            item_id = stack["item_id"]

            if not item_id:
                continue

            if stack.get("properties") is not None:
                continue

            if item_id not in item_locations:
                item_locations[item_id] = []

            if equipment_id not in item_locations[item_id]:
                item_locations[item_id].append(equipment_id)

            if equipment["type"] == "warehouse":

                duplicate_material_slots.setdefault(
                    equipment_id, {}
                )

                duplicate_material_slots[equipment_id].setdefault(
                    item_id, 0
                )

                duplicate_material_slots[equipment_id][item_id] += 1

    for request in requests:

        item_id = request["item_id"]
        quantity = request["quantity"]

        allocated = 0
        destination = None
        reason = ""

        existing_locations = item_locations.get(item_id, [])

        duplicate_in_warehouse = any(
            slot_counts.get(item_id, 0) > 1
            for slot_counts in duplicate_material_slots.values()
        )

        if duplicate_in_warehouse:

            reason = "Duplicate material slots detected"

        elif len(existing_locations) > 1:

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

            elif target["type"] == "warehouse":

                existing_stacks = [
                    stack
                    for stack in target.get("stacks", [])
                    if stack.get("item_id") == item_id
                    and stack.get("properties") is None
                ]

                if len(existing_stacks) != 1:

                    reason = "Invalid existing material slot count"

                else:

                    stack = existing_stacks[0]

                    available_existing = max(
                        0,
                        stack.get("capacity", 0)
                        - stack.get("count", 0)
                    )

                    if available_existing <= 0:

                        reason = "Existing material slot is full"

                    else:

                        allocated = min(
                            quantity,
                            available_existing
                        )

                        destination = {
                            "equipment_id": equipment_id,
                            "equipment_name": target["name"],
                            "equipment_type": "warehouse",
                            "quantity": allocated,
                            "slot_count": 0,
                            "slot_index": stack.get("slot_index")
                        }

                        reason = "Existing material slot"

            elif target["type"] == "storage_bin":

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

                reason = "Unsupported existing storage type"

        else:

            for equipment in equipment_list:

                if equipment["type"] != "warehouse":
                    continue

                equipment_id = equipment["id"]

                empty_slots = warehouse_empty_slots.get(
                    equipment_id, 0
                )

                slot_capacity = equipment.get(
                    "slot_capacity", 0
                )

                if empty_slots <= 0 or slot_capacity <= 0:
                    continue

                allocated = min(
                    quantity,
                    slot_capacity
                )

                warehouse_empty_slots[equipment_id] -= 1

                destination = {
                    "equipment_id": equipment_id,
                    "equipment_name": equipment["name"],
                    "equipment_type": "warehouse",
                    "quantity": allocated,
                    "slot_count": 1,
                    "slot_index": None
                }

                reason = "Single Empty Warehouse Slot"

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
                reason = "No available single storage slot"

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
