# ==========================================
# STORAGE MANAGER
# INVENTORY QUERY API v1.6
#
# DESIGN:
# - Require explicit outpost IDs for every inventory scan.
# - Use one scoped snapshot API.
# - Reuse scoped inventory snapshots.
# - Include Nocturna inventory only when home is scanned.
# - Provide read-only outpost inventory queries.
# ==========================================

from storage.core.equipment import (
    get_home_outpost_reference,
)
from storage.core.inventory import (
    scan_inventory,
)


def _validate_outpost_id(outpost_id):

    if (
        not isinstance(outpost_id, str)
        or not outpost_id.strip()
    ):
        raise ValueError("A valid outpost_id is required")


def _validate_outpost_ids(outpost_ids):

    if not isinstance(outpost_ids, (list, tuple)):
        raise ValueError("outpost_ids must be a list or tuple")

    if not outpost_ids:
        raise ValueError("outpost_ids must not be empty")

    for outpost_id in outpost_ids:
        _validate_outpost_id(outpost_id)


def _build_snapshot(data):

    global_inventory = data.get("global_inventory")

    nocturna_stacks = (
        global_inventory.get("stacks", [])
        if global_inventory is not None
        else None
    )

    inventory_totals = data.get("inventory_totals", {})

    return {
        "success": data.get("success", False),
        "scope": "outposts",
        "scanned_outposts": data.get("scanned_outposts", []),
        "outposts": data.get("outpost_totals", {}),
        "equipment": data.get("equipment", []),
        "nocturna": inventory_totals.get("material_totals", {}),
        "nocturna_stacks": nocturna_stacks,
        "nocturna_count": inventory_totals.get("count", 0),
        "nocturna_capacity": inventory_totals.get("capacity", 0),
        "nocturna_space": inventory_totals.get("space", 0),
        "physical_totals": data.get("physical_totals", {}),
        "home_outpost_id": data.get("home_outpost_id"),
        "errors": data.get("scan_errors") or [],
    }


def get_outposts_snapshot(outpost_ids):

    _validate_outpost_ids(outpost_ids)

    data = scan_inventory(outpost_ids)

    return _build_snapshot(data)


def get_outpost_inventory(outpost_id, snapshot=None):

    _validate_outpost_id(outpost_id)

    if snapshot is None:
        snapshot = get_outposts_snapshot([outpost_id])

    outpost = snapshot["outposts"].get(outpost_id)

    if outpost is None:
        return {}

    return outpost.get("material_totals", {})


def get_outpost_counts(
    outpost_id,
    item_ids,
    snapshot=None
):

    _validate_outpost_id(outpost_id)

    if snapshot is None:
        snapshot = get_outposts_snapshot([outpost_id])

    outpost = snapshot["outposts"].get(outpost_id)

    if outpost is None:

        if isinstance(item_ids, str):
            return 0

        return {
            item_id: 0
            for item_id in item_ids
        }

    inventory = outpost.get("material_totals", {})

    if isinstance(item_ids, str):
        return inventory.get(item_ids, 0)

    return {
        item_id: inventory.get(item_id, 0)
        for item_id in item_ids
    }


def get_nocturna_inventory(snapshot=None):

    if snapshot is None:

        home_ref = get_home_outpost_reference()

        if home_ref is None:
            return {}

        snapshot = get_outposts_snapshot([
            home_ref.id
        ])

    home_outpost_id = snapshot.get("home_outpost_id")

    if home_outpost_id is None:
        return {}

    if home_outpost_id not in snapshot.get("scanned_outposts", []):
        return {}

    return snapshot.get("nocturna", {})


def get_nocturna_count(item_id, snapshot=None):

    inventory = get_nocturna_inventory(snapshot)

    return inventory.get(item_id, 0)


def check_requirements(
    outpost_id,
    requirements,
    snapshot=None
):

    _validate_outpost_id(outpost_id)

    if snapshot is None:
        snapshot = get_outposts_snapshot([outpost_id])

    outpost = snapshot["outposts"].get(outpost_id)

    if outpost is None:
        return {
            "success": False,
            "outpost_id": outpost_id,
            "all_satisfied": False,
            "available": {},
            "required": dict(requirements),
            "missing": dict(requirements),
            "error": "OUTPOST_NOT_FOUND",
        }

    inventory = outpost.get("material_totals", {})

    result = {
        "success": True,
        "outpost_id": outpost_id,
        "all_satisfied": True,
        "available": {},
        "required": {},
        "missing": {},
        "error": None,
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


def get_inventory_report(outpost_ids):

    return get_outposts_snapshot(outpost_ids)