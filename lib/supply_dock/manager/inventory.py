# ==========================================
# SUPPLY DOCK MANAGER
# INVENTORY ACCESS v1.2
#
# DESIGN:
# - Scan inventory for configured outposts.
# - Discover eligible transfer sources through Storage Manager.
# - Aggregate available stock across outposts.
# - Reuse inventory snapshots within a manager cycle.
# - Provide exact variant-level source counts.
# ==========================================

from storage.core.inventory import scan_inventory
from storage.core.registry import get_transfer_source_types


def get_inventory(outpost_ids):
    inventory = scan_inventory(outpost_ids)

    if not inventory.get("success"):
        raise RuntimeError("Inventory scan failed")

    if inventory.get("scan_errors"):
        print("INVENTORY WARNINGS:", inventory["scan_errors"])

    return inventory


def get_inventory_for_outpost(inventory, outpost_id):
    outpost_totals = inventory.get("outpost_totals", {})
    outpost = outpost_totals.get(outpost_id)

    if outpost is None:
        raise RuntimeError(
            "Outpost missing from inventory snapshot: "
            + str(outpost_id)
        )

    return {
        "equipment": outpost.get("equipment", []),
        "outpost_id": outpost_id
    }


def get_available_transfer_sources(inventory):
    transfer_source_types = get_transfer_source_types()

    print("REGISTERED TRANSFER SOURCE TYPES:", transfer_source_types)

    sources = []

    for entry in inventory.get("equipment", []):
        if entry.get("type") not in transfer_source_types:
            continue

        if not entry.get("powered"):
            continue

        if not entry.get("id"):
            continue

        sources.append(entry)

    print("AVAILABLE TRANSFER SOURCES:", len(sources))

    return sources


def get_aggregate_stock(inventory_or_outpost_ids):
    if isinstance(inventory_or_outpost_ids, dict):
        inventory = inventory_or_outpost_ids
    else:
        inventory = get_inventory(inventory_or_outpost_ids)

    sources = get_available_transfer_sources(inventory)

    totals = {}

    for source in sources:
        for stack in source.get("stacks", []):
            item_id = stack.get("item_id")
            count = stack.get("count", 0)

            if not item_id:
                continue

            if (
                not isinstance(count, int)
                or isinstance(count, bool)
                or count <= 0
            ):
                continue

            totals[item_id] = (
                totals.get(item_id, 0) + count
            )

    return totals


def get_source_item_count(entry, item_id, properties=None):
    total = 0

    for stack in entry.get("stacks", []):
        if stack.get("item_id") != item_id:
            continue

        if stack.get("properties") != properties:
            continue

        count = stack.get("count", 0)

        if (
            isinstance(count, int)
            and not isinstance(count, bool)
            and count > 0
        ):
            total += count

    return total


def get_source_item_properties(entries, item_id):
    variants = []

    for entry in entries:
        for stack in entry.get("stacks", []):
            if stack.get("item_id") != item_id:
                continue

            properties = stack.get("properties")

            if properties not in variants:
                variants.append(properties)

    return variants


def get_source_count_by_id(
    inventory,
    source_id,
    item_id,
    properties=None
):
    for entry in inventory.get("equipment", []):
        if entry.get("id") == source_id:
            return get_source_item_count(
                entry,
                item_id,
                properties
            )

    return None
