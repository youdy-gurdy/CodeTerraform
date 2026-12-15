# ==========================================
# STORAGE MANAGER
# INVENTORY QUERY API v1.3
#
# DESIGN:
# - Provide read-only queries for global and outpost inventory.
# - Use outpost-limited scans for local inventory queries.
# - Reuse inventory snapshots across multiple queries.
# - Include Nocturna inventory in home outpost queries.
# - Perform no transfers or reservations.
# ==========================================

from storage.core.inventory import (
    HOME_OUTPOST_ID,
    scan_inventory,
)


def _scan():
    return scan_inventory()


def _get_material_totals(data):
    return data.get("material_totals", {})


def _get_global_totals(data):
    return (
        data.get("all_totals", {})
        .get("material_totals", {})
    )


def _get_nocturna_totals(data):
    return (
        data.get("inventory_totals", {})
        .get("material_totals", {})
    )


def _get_nocturna_stacks(data):

    inventory = data.get("global_inventory") or {}

    return inventory.get("stacks", [])


def _build_snapshot(data):

    return {
        "success": data.get("success", False),
        "global": _get_global_totals(data),
        "outposts": data.get("outpost_totals", {}),
        "equipment": data.get("physical_equipment", []),
        "nocturna": _get_nocturna_totals(data),
        "nocturna_stacks": _get_nocturna_stacks(data),
        "nocturna_count": data.get(
            "inventory_totals", {}
        ).get("count", 0),
        "nocturna_capacity": data.get(
            "inventory_totals", {}
        ).get("capacity", 0),
        "nocturna_space": data.get(
            "inventory_totals", {}
        ).get("space", 0),
        "physical_totals": data.get(
            "physical_totals", {}
        ),
        "home_outpost_id": data.get(
            "home_outpost_id"
        ),
        "discovered_outposts": data.get(
            "discovered_outposts", []
        ),
        "errors": data.get("scan_errors") or []
    }


def get_inventory_snapshot():

    data = _scan()

    return _build_snapshot(data)


def get_outpost_inventory_snapshot(outpost_id):

    data = scan_inventory([outpost_id])

    return _build_snapshot(data)


def get_global_inventory():

    snapshot = get_inventory_snapshot()

    return snapshot["global"]


def get_global_count(item_id, snapshot=None):

    if snapshot is None:
        snapshot = get_inventory_snapshot()

    return snapshot["global"].get(item_id, 0)


def get_outpost_inventory(outpost_id, snapshot=None):

    if snapshot is None:
        snapshot = get_outpost_inventory_snapshot(
            outpost_id
        )

    outpost = snapshot["outposts"].get(outpost_id)

    if outpost is None:
        return {}

    return _get_material_totals(outpost)


def get_outpost_counts(
    outpost_id,
    item_ids,
    snapshot=None
):

    if snapshot is None:
        snapshot = get_outpost_inventory_snapshot(
            outpost_id
        )

    outpost = snapshot["outposts"].get(outpost_id)

    if outpost is None:
        if isinstance(item_ids, str):
            return 0

        return {
            item_id: 0
            for item_id in item_ids
        }

    inventory = _get_material_totals(outpost)

    if isinstance(item_ids, str):
        return inventory.get(item_ids, 0)

    return {
        item_id: inventory.get(item_id, 0)
        for item_id in item_ids
    }


def get_equipment_inventory(
    equipment_id,
    snapshot=None
):

    if snapshot is None:
        snapshot = get_inventory_snapshot()

    for equipment in snapshot["equipment"]:
        if equipment.get("id") == equipment_id:
            return equipment

    return None


def get_equipment_count(
    equipment_id,
    item_id,
    snapshot=None
):

    equipment = get_equipment_inventory(
        equipment_id,
        snapshot
    )

    if equipment is None:
        return 0

    total = 0

    for stack in equipment.get("stacks", []):

        stack_item = stack.get(
            "item_id",
            stack.get("id")
        )

        if stack_item == item_id:
            total += stack.get("count", 0)

    return total


def get_nocturna_inventory(snapshot=None):

    if snapshot is None:
        snapshot = get_outpost_inventory_snapshot(
            HOME_OUTPOST_ID
        )

    return snapshot["nocturna"]


def get_nocturna_count(item_id, snapshot=None):

    inventory = get_nocturna_inventory(snapshot)

    return inventory.get(item_id, 0)


def check_requirements(
    outpost_id,
    requirements,
    snapshot=None
):

    if snapshot is None:
        snapshot = get_outpost_inventory_snapshot(
            outpost_id
        )

    outpost = snapshot["outposts"].get(outpost_id)

    if outpost is None:
        return {
            "success": False,
            "outpost_id": outpost_id,
            "all_satisfied": False,
            "available": {},
            "required": dict(requirements),
            "missing": dict(requirements),
            "error": "OUTPOST_NOT_FOUND"
        }

    inventory = _get_material_totals(outpost)

    result = {
        "success": True,
        "outpost_id": outpost_id,
        "all_satisfied": True,
        "available": {},
        "required": {},
        "missing": {},
        "error": None
    }

    for item_id, required in requirements.items():

        available = inventory.get(item_id, 0)

        missing = max(
            0,
            required - available
        )

        result["available"][item_id] = available
        result["required"][item_id] = required
        result["missing"][item_id] = missing

        if missing > 0:
            result["all_satisfied"] = False

    return result


def has_item(
    item_id,
    required_count=1,
    snapshot=None
):

    count = get_global_count(
        item_id,
        snapshot
    )

    return count >= required_count


def get_missing_count(
    item_id,
    required_count,
    snapshot=None
):

    count = get_global_count(
        item_id,
        snapshot
    )

    return max(
        0,
        required_count - count
    )


def get_inventory_report():

    return get_inventory_snapshot()