# ==========================================
# STORAGE MANAGER
# DESTINATION MANAGER v1.8
#
# DESIGN:
# - Allocate destinations by exact item properties.
# - Prioritize existing matching material slots.
# - Track reserved empty slots across related destination requests.
# - Reuse supplied inventory snapshots to avoid repeated scans.
# - Allow one or more Storage Bins for the same item variant.
# - Store radioactive items only in Lead Casks.
# ==========================================

from .query import get_outposts_snapshot


RADIOACTIVE_ITEM_IDS = (
    "raw_uranium",
    "fuel_rod",
)


def properties_match(left, right):
    return left == right


def request_matches(left, right):
    return (
        left["item_id"] == right["item_id"]
        and properties_match(
            left.get("properties"),
            right.get("properties")
        )
    )


def normalize_requests(items):

    requests = []

    for item in items:

        item_id = item["item_id"]
        quantity = item["quantity"]
        properties = item.get("properties")

        if quantity <= 0:
            continue

        existing = None

        for request in requests:

            if request_matches(
                request,
                {
                    "item_id": item_id,
                    "properties": properties,
                }
            ):
                existing = request
                break

        if existing is None:

            requests.append({
                "item_id": item_id,
                "quantity": quantity,
                "properties": properties,
            })

        else:

            existing["quantity"] += quantity

    return requests


def allocate_destinations(
    equipment_list,
    requests,
    reserved_slots=None,
    allowed_types=None
):

    reserved_slots = reserved_slots or {}

    results = []

    used_equipment = set()

    warehouse_empty_slots = {}

    variant_locations = {}
    duplicate_variant_slots = {}

    for equipment in equipment_list:

        equipment_id = equipment["id"]
        equipment_type = equipment["type"]

        if equipment_type not in (
            "warehouse",
            "storage_bin",
            "lead_cask",
        ):
            continue

        if equipment_type == "warehouse":

            warehouse_empty_slots[equipment_id] = max(
                0,
                equipment.get("empty_slots", 0)
                - reserved_slots.get(equipment_id, 0)
            )

        for stack in equipment.get("stacks", []):

            item_id = stack.get("item_id")

            if not item_id:
                continue

            if (
                equipment_type == "lead_cask"
                and item_id not in RADIOACTIVE_ITEM_IDS
            ):
                continue

            variant = {
                "item_id": item_id,
                "properties": stack.get("properties"),
            }

            location_entry = None

            for entry in variant_locations.get(item_id, []):

                if properties_match(
                    entry["properties"],
                    variant["properties"]
                ):
                    location_entry = entry
                    break

            if location_entry is None:

                location_entry = {
                    "properties": variant["properties"],
                    "equipment_ids": [],
                }

                variant_locations.setdefault(
                    item_id, []
                ).append(location_entry)

            if equipment_id not in location_entry["equipment_ids"]:

                location_entry["equipment_ids"].append(
                    equipment_id
                )

            if equipment_type == "warehouse":

                duplicate_variant_slots.setdefault(
                    equipment_id, []
                )

                slot_entry = None

                for entry in duplicate_variant_slots[equipment_id]:

                    if (
                        entry["item_id"] == item_id
                        and properties_match(
                            entry["properties"],
                            variant["properties"]
                        )
                    ):
                        slot_entry = entry
                        break

                if slot_entry is None:

                    duplicate_variant_slots[equipment_id].append({
                        "item_id": item_id,
                        "properties": variant["properties"],
                        "count": 0,
                    })

                    slot_entry = (
                        duplicate_variant_slots[equipment_id][-1]
                    )

                slot_entry["count"] += 1

    for request in requests:

        item_id = request["item_id"]
        quantity = request["quantity"]
        properties = request.get("properties")

        allocated = 0
        destination = None
        reason = ""

        matching_locations = []

        for entry in variant_locations.get(item_id, []):

            if properties_match(
                entry["properties"],
                properties
            ):
                matching_locations = entry["equipment_ids"]
                break

        duplicate_in_warehouse = False

        for equipment_slots in duplicate_variant_slots.values():

            for slot_entry in equipment_slots:

                if (
                    slot_entry["item_id"] == item_id
                    and properties_match(
                        slot_entry["properties"],
                        properties
                    )
                    and slot_entry["count"] > 1
                ):
                    duplicate_in_warehouse = True
                    break

            if duplicate_in_warehouse:
                break

        if duplicate_in_warehouse:

            reason = "Duplicate material variant slots detected"

        elif (
            len(matching_locations) > 1
            and not all(
                next(
                    (
                        equipment.get("type")
                        for equipment in equipment_list
                        if equipment.get("id") == equipment_id
                    ),
                    None
                ) == "storage_bin"
                for equipment_id in matching_locations
            )
        ):

            reason = "Item variant exists in multiple storage locations"

        elif item_id in RADIOACTIVE_ITEM_IDS and properties is not None:

            reason = "Lead Cask does not support item properties"

        elif len(matching_locations) >= 1:

            matching_targets = [
                equipment
                for equipment in equipment_list
                if equipment.get("id") in matching_locations
            ]

            if (
                matching_targets
                and all(
                    target.get("type") == "storage_bin"
                    for target in matching_targets
                )
            ):

                available_bins = [
                    target
                    for target in matching_targets
                    if (
                        target.get("space", 0) > 0
                        and target.get("id") not in used_equipment
                    )
                ]

                full_quantity_bins = [
                    target
                    for target in available_bins
                    if target.get("space", 0) >= quantity
                ]

                selected_bin = None

                if full_quantity_bins:

                    selected_bin = max(
                        full_quantity_bins,
                        key=lambda target: target.get("space", 0)
                    )

                elif available_bins:

                    selected_bin = max(
                        available_bins,
                        key=lambda target: target.get("space", 0)
                    )

                if (
                    selected_bin is None
                    or selected_bin.get("space", 0) < quantity
                ):

                    empty_bins = [
                        equipment
                        for equipment in equipment_list
                        if (
                            equipment.get("type") == "storage_bin"
                            and equipment.get("is_empty", False)
                            and equipment.get("id") not in used_equipment
                            and reserved_slots.get(
                                equipment.get("id"), 0
                            ) <= 0
                            and (
                                allowed_types is None
                                or "storage_bin" in allowed_types
                            )
                            and equipment.get("space", 0) >= quantity
                        )
                    ]

                    if empty_bins:

                        selected_bin = max(
                            empty_bins,
                            key=lambda target: target.get("space", 0)
                        )

                if selected_bin is None:

                    reason = "No available Storage Bin capacity"

                else:

                    equipment_id = selected_bin["id"]
                    allocated = min(
                        quantity,
                        selected_bin.get("space", 0)
                    )

                    destination = {
                        "equipment_id": equipment_id,
                        "equipment_name": selected_bin["name"],
                        "equipment_type": "storage_bin",
                        "quantity": allocated,
                        "slot_count": 0,
                    }

                    used_equipment.add(equipment_id)

                    reason = "Existing or empty Storage Bin"

                target = None

            else:

                equipment_id = (
                    matching_locations[0]
                    if matching_locations else None
                )

                target = next(
                    (
                        equipment
                        for equipment in equipment_list
                        if equipment["id"] == equipment_id
                    ),
                    None
                )

            if destination is not None:
                pass

            elif (
                target is None
                and reason == "No available Storage Bin capacity"
            ):

                pass

            elif target is None:

                reason = "Existing storage equipment not found"

            elif item_id in RADIOACTIVE_ITEM_IDS:

                if target["type"] != "lead_cask":

                    reason = "Radioactive items must be stored in Lead Cask"

                elif (
                    allowed_types is not None
                    and "lead_cask" not in allowed_types
                ):

                    reason = "Lead Cask destination is not allowed"

                else:

                    available_space = max(
                        0,
                        target.get("space", 0)
                    )

                    if available_space <= 0:

                        reason = "Existing Lead Cask is full"

                    else:

                        allocated = min(
                            quantity,
                            available_space
                        )

                        destination = {
                            "equipment_id": equipment_id,
                            "equipment_name": target["name"],
                            "equipment_type": "lead_cask",
                            "quantity": allocated,
                            "slot_count": 0,
                        }

                        reason = "Existing Lead Cask"

            elif target["type"] == "warehouse":

                existing_stacks = [
                    stack
                    for stack in target.get("stacks", [])
                    if (
                        stack.get("item_id") == item_id
                        and properties_match(
                            stack.get("properties"),
                            properties
                        )
                    )
                ]

                if len(existing_stacks) != 1:

                    reason = "Invalid existing material variant slot count"

                else:

                    stack = existing_stacks[0]

                    available_existing = max(
                        0,
                        stack.get("capacity", 0)
                        - stack.get("count", 0)
                    )

                    if available_existing <= 0:

                        reason = "Existing material variant slot is full"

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
                            "slot_index": stack.get("slot_index"),
                        }

                        reason = "Existing material variant slot"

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
                        "slot_count": 1,
                    }

                    used_equipment.add(equipment_id)

                    reason = "Existing Storage Bin"

            else:

                reason = "Unsupported existing storage type"

        elif item_id in RADIOACTIVE_ITEM_IDS:

            if properties is not None:

                reason = "Lead Cask does not support item properties"

            elif (
                allowed_types is not None
                and "lead_cask" not in allowed_types
            ):

                reason = "Lead Cask destination is not allowed"

            else:

                for equipment in equipment_list:

                    if equipment["type"] != "lead_cask":
                        continue

                    equipment_id = equipment["id"]

                    if (
                        not equipment.get("is_empty", False)
                        or equipment_id in used_equipment
                        or reserved_slots.get(equipment_id, 0) > 0
                    ):
                        continue

                    available_space = max(
                        0,
                        equipment.get("space", 0)
                    )

                    if available_space <= 0:
                        continue

                    allocated = min(
                        quantity,
                        available_space
                    )

                    destination = {
                        "equipment_id": equipment_id,
                        "equipment_name": equipment["name"],
                        "equipment_type": "lead_cask",
                        "quantity": allocated,
                        "slot_count": 1,
                    }

                    used_equipment.add(equipment_id)

                    reason = "Empty Lead Cask"

                    break

                if destination is None:
                    reason = "No available Lead Cask"

        else:

            for equipment in equipment_list:

                if equipment["type"] != "warehouse":
                    continue

                if (
                    allowed_types is not None
                    and "warehouse" not in allowed_types
                ):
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
                    "slot_index": None,
                }

                reason = "Single Empty Warehouse Slot"

                break

            if destination is None:

                for equipment in equipment_list:

                    if equipment["type"] != "storage_bin":
                        continue

                    if (
                        allowed_types is not None
                        and "storage_bin" not in allowed_types
                    ):
                        continue

                    equipment_id = equipment["id"]

                    if (
                        not equipment["is_empty"]
                        or equipment_id in used_equipment
                        or reserved_slots.get(equipment_id, 0) > 0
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
                        "slot_count": 1,
                    }

                    used_equipment.add(equipment_id)

                    reason = "Empty Storage Bin"

                    break

            if destination is None:
                reason = "No available single storage slot"

        unallocated = quantity - allocated

        results.append({
            "item_id": item_id,
            "properties": properties,
            "requested": quantity,
            "allocated": allocated,
            "unallocated": unallocated,
            "success": allocated > 0,
            "reason": reason,
            "destinations": (
                [destination]
                if destination is not None
                else []
            ),
        })

    return results


def get_destinations(
    outpost_id,
    items,
    allowed_types=None,
    snapshot=None,
    reserved_slots=None
):

    if snapshot is None:
        snapshot = get_outposts_snapshot([outpost_id])

    if not snapshot.get("success", False) or snapshot.get("errors"):

        return {
            "success": False,
            "reason": "Inventory scan failed",
            "items": [],
            "scan_errors": snapshot.get("errors", []),
        }

    scanned_outposts = snapshot.get("scanned_outposts", [])

    if outpost_id not in scanned_outposts:

        return {
            "success": False,
            "reason": "Outpost not found in snapshot",
            "items": [],
            "scan_errors": [],
        }

    requests = normalize_requests(items)

    has_radioactive_request = any(
        request["item_id"] in RADIOACTIVE_ITEM_IDS
        for request in requests
    )

    equipment_list = [
        equipment
        for equipment in snapshot.get("equipment", [])
        if (
            equipment.get("outpost_id") == outpost_id
            and (
                allowed_types is None
                or equipment.get("type") in allowed_types
                or (
                    has_radioactive_request
                    and equipment.get("type") in (
                        "warehouse",
                        "storage_bin",
                        "lead_cask",
                    )
                )
            )
        )
    ]

    results = allocate_destinations(
        equipment_list,
        requests,
        reserved_slots,
        allowed_types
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
        "items": results,
    }


def get_destination(
    outpost_id,
    item_id,
    quantity,
    properties=None,
    allowed_types=None,
    snapshot=None,
    reserved_slots=None
):

    result = get_destinations(
        outpost_id,
        [
            {
                "item_id": item_id,
                "quantity": quantity,
                "properties": properties,
            }
        ],
        allowed_types,
        snapshot,
        reserved_slots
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
        "properties": properties,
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
        ),
    }
