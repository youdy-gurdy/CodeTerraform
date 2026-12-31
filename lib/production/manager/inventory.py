# ==========================================
# PRODUCTION
# INVENTORY v1.8
#
# DESIGN:
# - Query inventory for the assigned outpost.
# - Manage production targets from local inventory.
# - Support separate hysteresis thresholds for stock items.
# ==========================================

from storage.core.query import (
    get_outposts_snapshot,
    get_outpost_inventory,
)

from storage.core.destinations import (
    RADIOACTIVE_ITEM_IDS,
)


def get_inventory(outpost_id):

    try:
        snapshot = get_outposts_snapshot(
            [outpost_id]
        )

    except Exception as error:
        print(
            "INVENTORY SNAPSHOT ERROR:",
            str(error)
        )
        return None

    if not isinstance(snapshot, dict):
        print("INVALID INVENTORY SNAPSHOT")
        return None

    if not snapshot.get("success", False):
        print(
            "INVENTORY SNAPSHOT FAILED:",
            snapshot.get("errors", [])
        )
        return None

    scanned_outposts = snapshot.get(
        "scanned_outposts",
        []
    )

    if outpost_id not in scanned_outposts:
        print(
            "OUTPOST NOT FOUND IN SNAPSHOT:",
            outpost_id
        )
        return None

    try:
        material_totals = get_outpost_inventory(
            outpost_id,
            snapshot
        )

    except Exception as error:
        print(
            "OUTPOST INVENTORY QUERY ERROR:",
            str(error)
        )
        return None

    if not isinstance(material_totals, dict):
        print(
            "INVALID OUTPOST INVENTORY:",
            outpost_id
        )
        return None

    equipment = snapshot.get("equipment", [])

    if not isinstance(equipment, list):
        print("INVALID EQUIPMENT SNAPSHOT")
        return None

    outpost_equipment = []

    for entry in equipment:

        if not isinstance(entry, dict):
            continue

        if entry.get("outpost_id") != outpost_id:
            continue

        outpost_equipment.append(entry)

    return {
        "success": True,
        "snapshot": snapshot,
        "material_totals": material_totals,
        "equipment": outpost_equipment,
    }


def get_item_storage(item_id, equipment, storage_cache=None):

    if storage_cache is not None and item_id in storage_cache:
        return storage_cache[item_id]

    matches = []

    for entry in equipment:

        equipment_type = entry.get("type")

        total_count = 0
        total_capacity = 0
        found_item = False

        for stack in entry.get("stacks", []):

            if stack.get("item_id") != item_id:
                continue

            found_item = True

            total_count += stack.get("count", 0)
            total_capacity += stack.get("capacity", 0)

        # Storage Bin and Lead Cask expose capacity
        # through the equipment scanner, not individual stacks.
        if found_item and equipment_type in (
            "storage_bin",
            "lead_cask",
        ):

            total_count = entry.get("count", 0)
            total_capacity = entry.get("capacity", 0)

        if not found_item:
            continue

        if total_capacity <= 0:
            continue

        matches.append({
            "id": entry.get("id"),
            "material": item_id,
            "count": total_count,
            "capacity": total_capacity,
            "space": max(0, total_capacity - total_count),
            "equipment_type": equipment_type,
        })

    if len(matches) > 1:
        print(
            "DUPLICATE STORAGE LOCATION:",
            item_id
        )

        if storage_cache is not None:
            storage_cache[item_id] = None

        return None

    # 1. Prefer an existing storage location.
    if matches:
        result = matches[0]

        if storage_cache is not None:
            storage_cache[item_id] = result

        return result

    # 2. Radioactive items must use an empty Lead Cask.
    if item_id in RADIOACTIVE_ITEM_IDS:

        for entry in equipment:

            if entry.get("type") != "lead_cask":
                continue

            if not entry.get("is_empty", False):
                continue

            capacity = entry.get("capacity", 0)

            if capacity <= 0:
                continue

            result = {
                "id": entry.get("id"),
                "material": item_id,
                "count": 0,
                "capacity": capacity,
                "space": capacity,
                "equipment_type": "lead_cask",
            }

            if storage_cache is not None:
                storage_cache[item_id] = result

            return result

        # Never use Warehouse as a fallback
        # for radioactive items.
        if storage_cache is not None:
            storage_cache[item_id] = None

        return None

    # 3. Non-radioactive items can use an empty Warehouse slot.
    for entry in equipment:

        if entry.get("type") != "warehouse":
            continue

        if entry.get("empty_slots", 0) <= 0:
            continue

        slot_capacity = entry.get("slot_capacity", 0)

        if slot_capacity <= 0:
            continue

        result = {
            "id": entry.get("id"),
            "material": item_id,
            "count": 0,
            "capacity": slot_capacity,
            "space": slot_capacity,
            "equipment_type": "warehouse",
        }

        if storage_cache is not None:
            storage_cache[item_id] = result

        return result

    if storage_cache is not None:
        storage_cache[item_id] = None

    return None


def update_targets(
    equipment,
    active_items,
    target_items,
    start_threshold,
    stop_threshold,
    stock_items=None,
    stock_start_threshold=0.05,
    stock_stop_threshold=0.15,
    storage_cache=None
):

    stock_items = set(stock_items or [])

    for item_id in active_items:

        storage = get_item_storage(
            item_id,
            equipment,
            storage_cache
        )

        if storage is None:

            # No storage capacity available.
            # Dispatch destination checks remain authoritative.
            target_items.add(item_id)
            continue

        capacity = storage.get("capacity", 0)

        if capacity <= 0:
            target_items.discard(item_id)
            continue

        fill = storage.get("count", 0) / capacity

        if item_id in stock_items:

            # Hysteresis: start below 5%, stop at or above 15%.
            # Between the thresholds, preserve the current target state.
            if fill < stock_start_threshold:
                target_items.add(item_id)

            elif fill >= stock_stop_threshold:
                target_items.discard(item_id)

            continue

        if fill < start_threshold:
            target_items.add(item_id)

        elif fill >= stop_threshold:
            target_items.discard(item_id)
