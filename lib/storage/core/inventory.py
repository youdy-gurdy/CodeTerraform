# ==========================================
# STORAGE MANAGER
# INVENTORY SCANNER v1.5
#
# DESIGN:
# - Require explicit outpost IDs.
# - Scan only requested outposts.
# - Include Nocturna inventory only when home is requested.
# - Preserve item variants by exact properties.
# - Keep inventory operations read-only.
# ==========================================

from .equipment import (
    build_equipment_master,
    get_home_outpost_reference,
)
from .scanners import scan_equipment, scan_global_inventory


def add_material_totals(target, stacks):

    for stack in stacks:

        item_id = stack["item_id"]
        count = stack["count"]

        target[item_id] = (
            target.get(item_id, 0) + count
        )


def add_variant_totals(target, stacks):

    for stack in stacks:

        item_id = stack["item_id"]
        properties = stack.get("properties")
        count = stack["count"]

        existing = None

        for variant in target:

            if (
                variant["item_id"] == item_id
                and variant["properties"] == properties
            ):
                existing = variant
                break

        if existing is None:

            target.append({
                "item_id": item_id,
                "properties": properties,
                "count": count,
            })

        else:

            existing["count"] += count


def create_totals():

    return {
        "count": 0,
        "capacity": 0,
        "space": 0,
        "material_totals": {},
        "variant_totals": [],
    }


def create_outpost_entry(outpost_id, outpost_name):

    return {
        "outpost_id": outpost_id,
        "outpost_name": outpost_name,
        "equipment_count": 0,
        "count": 0,
        "capacity": 0,
        "space": 0,
        "material_totals": {},
        "variant_totals": [],
        "equipment": [],
        "global_inventory_included": False,
    }


def validate_outpost_ids(outpost_ids):

    if not isinstance(outpost_ids, (list, tuple)):
        raise ValueError("outpost_ids must be a list or tuple")

    if not outpost_ids:
        raise ValueError("outpost_ids must not be empty")

    for outpost_id in outpost_ids:

        if (
            not isinstance(outpost_id, str)
            or not outpost_id.strip()
        ):
            raise ValueError("Every outpost ID must be a non-empty string")

    return list(dict.fromkeys(outpost_ids))


def resolve_outposts(outpost_ids, home_ref):

    if home_ref is None:
        raise RuntimeError("Home outpost unavailable")

    home_outpost_id = home_ref.id

    resolved = {}

    for outpost_id in outpost_ids:

        if outpost_id == home_outpost_id:

            resolved[outpost_id] = {
                "id": home_outpost_id,
                "name": home_ref.name,
            }

            continue

        outpost = get_component(outpost_id)

        if outpost is None:
            raise ValueError("Outpost not found: " + outpost_id)

        resolved[outpost_id] = {
            "id": outpost_id,
            "name": outpost.name(),
        }

    return resolved


def create_failed_scan_result(error, home_outpost_id=None):

    return {
        "success": False,
        "detected": 0,
        "scanned": 0,
        "scanned_outposts": [],
        "physical_equipment": [],
        "physical_totals": create_totals(),
        "global_inventory": None,
        "inventory_totals": create_totals(),
        "outpost_totals": {},
        "all_totals": {
            "count": 0,
            "material_totals": {},
            "variant_totals": [],
            "physical_capacity": 0,
            "physical_space": 0,
            "inventory_slot_capacity": 0,
            "inventory_empty_slots": 0,
        },
        "material_totals": {},
        "variant_totals": [],
        "base_totals": {},
        "equipment": [],
        "capacity": 0,
        "count": 0,
        "space": 0,
        "home_outpost_id": home_outpost_id,
        "scan_errors": [{
            "equipment_id": "outpost_scan",
            "equipment_name": "Outpost Scan",
            "error": str(error),
        }],
    }


def scan_inventory(outpost_ids):

    selected_ids = validate_outpost_ids(outpost_ids)

    home_ref = None
    home_outpost_id = None

    try:

        home_ref = get_home_outpost_reference()

        if home_ref is None:
            raise RuntimeError("Home outpost unavailable")

        home_outpost_id = home_ref.id

        requested_outposts = resolve_outposts(
            selected_ids,
            home_ref
        )

    except Exception as error:

        return create_failed_scan_result(
            error,
            home_outpost_id
        )

    outpost_totals = {}

    for outpost_id in selected_ids:

        outpost = requested_outposts[outpost_id]

        outpost_totals[outpost_id] = create_outpost_entry(
            outpost_id,
            outpost["name"]
        )

    scan_errors = []

    try:

        equipment_list = build_equipment_master(
            selected_ids,
            home_ref
        )

    except Exception as error:

        equipment_list = []

        scan_errors.append({
            "equipment_id": "equipment_master",
            "equipment_name": "Equipment Master",
            "error": str(error),
        })

    physical_equipment = []
    scanned_equipment = []

    physical_totals = create_totals()

    for equipment in equipment_list:

        try:

            result = scan_equipment(equipment)

            physical_equipment.append(result)
            scanned_equipment.append(result)

            count = result["count"]
            capacity = result["capacity"]
            space = result["space"]

            physical_totals["count"] += count
            physical_totals["capacity"] += capacity
            physical_totals["space"] += space

            outpost_id = result["outpost_id"]

            if outpost_id not in outpost_totals:
                raise RuntimeError(
                    "Equipment returned for an unrequested outpost: "
                    + str(outpost_id)
                )

            base = outpost_totals[outpost_id]

            base["equipment_count"] += 1
            base["count"] += count
            base["capacity"] += capacity
            base["space"] += space

            base["equipment"].append(result)

            add_material_totals(
                physical_totals["material_totals"],
                result["stacks"]
            )

            add_variant_totals(
                physical_totals["variant_totals"],
                result["stacks"]
            )

            add_material_totals(
                base["material_totals"],
                result["stacks"]
            )

            add_variant_totals(
                base["variant_totals"],
                result["stacks"]
            )

        except Exception as error:

            scan_errors.append({
                "equipment_id": equipment.get("id"),
                "equipment_name": equipment.get("name"),
                "error": str(error),
            })

    global_inventory = None
    inventory_totals = create_totals()

    if home_outpost_id in selected_ids:

        try:

            global_inventory = scan_global_inventory()

            scanned_equipment.append(global_inventory)

            inventory_totals["count"] = global_inventory["count"]
            inventory_totals["capacity"] = global_inventory["capacity"]
            inventory_totals["space"] = global_inventory["space"]

            add_material_totals(
                inventory_totals["material_totals"],
                global_inventory["stacks"]
            )

            add_variant_totals(
                inventory_totals["variant_totals"],
                global_inventory["stacks"]
            )

        except Exception as error:

            scan_errors.append({
                "equipment_id": "inventory",
                "equipment_name": "Nocturna Inventory",
                "error": str(error),
            })

    if (
        global_inventory is not None
        and home_outpost_id in outpost_totals
    ):

        home = outpost_totals[home_outpost_id]

        home["count"] += global_inventory["count"]

        add_material_totals(
            home["material_totals"],
            global_inventory["stacks"]
        )

        add_variant_totals(
            home["variant_totals"],
            global_inventory["stacks"]
        )

        home["inventory_slot_capacity"] = global_inventory["capacity"]

        home["inventory_slots_used"] = (
            global_inventory["slot_count"]
            - global_inventory["empty_slots"]
        )

        home["inventory_empty_slots"] = (
            global_inventory["empty_slots"]
        )

        home["global_inventory_included"] = True

    all_material_totals = dict(
        physical_totals["material_totals"]
    )

    for item_id, count in inventory_totals["material_totals"].items():

        all_material_totals[item_id] = (
            all_material_totals.get(item_id, 0) + count
        )

    all_variant_totals = []

    add_variant_totals(
        all_variant_totals,
        physical_totals["variant_totals"]
    )

    add_variant_totals(
        all_variant_totals,
        inventory_totals["variant_totals"]
    )

    all_totals = {
        "count": (
            physical_totals["count"]
            + inventory_totals["count"]
        ),
        "material_totals": all_material_totals,
        "variant_totals": all_variant_totals,
        "physical_capacity": physical_totals["capacity"],
        "physical_space": physical_totals["space"],
        "inventory_slot_capacity": inventory_totals["capacity"],
        "inventory_empty_slots": inventory_totals["space"],
    }

    return {
        "success": len(scan_errors) == 0,
        "detected": (
            len(equipment_list)
            + (1 if global_inventory is not None else 0)
        ),
        "scanned": len(scanned_equipment),
        "scanned_outposts": list(selected_ids),
        "physical_equipment": physical_equipment,
        "physical_totals": physical_totals,
        "global_inventory": global_inventory,
        "inventory_totals": inventory_totals,
        "outpost_totals": outpost_totals,
        "home_outpost_id": home_outpost_id,
        "all_totals": all_totals,
        "material_totals": all_material_totals,
        "variant_totals": all_variant_totals,
        "base_totals": outpost_totals,
        "equipment": scanned_equipment,
        "capacity": physical_totals["capacity"],
        "count": physical_totals["count"],
        "space": physical_totals["space"],
        "scan_errors": scan_errors,
    }