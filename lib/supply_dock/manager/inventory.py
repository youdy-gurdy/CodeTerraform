# ==========================================
# SUPPLY DOCK MANAGER
# INVENTORY ACCESS v1.0
#
# DESIGN:
# - Scan inventory for the configured outpost.
# - Discover eligible transfer sources through Storage Manager.
# - Provide source-level item counts for transfer planning.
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


def get_source_item_count(entry, item_id):
    total = 0

    for stack in entry.get("stacks", []):
        if stack.get("item_id") != item_id:
            continue

        if stack.get("properties") is not None:
            continue

        count = stack.get("count", 0)

        if isinstance(count, int) and count > 0:
            total += count

    return total


def get_source_count_by_id(inventory, source_id, item_id):
    for entry in inventory.get("equipment", []):
        if entry.get("id") == source_id:
            return get_source_item_count(entry, item_id)

    return None
