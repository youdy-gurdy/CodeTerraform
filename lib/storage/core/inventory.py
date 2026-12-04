# ==========================================
# STORAGE MANAGER
# INVENTORY SCANNER v1.2
#
# DESIGN:
# - Aggregate physical and global inventory data.
# - Include Nocturna inventory only when home is scanned.
# - Preserve item variants by exact properties.
# - Keep inventory operations read-only.
# ==========================================

from .equipment import build_equipment_master
from .scanners import scan_equipment, scan_global_inventory


HOME_OUTPOST_ID = "outpost_home"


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


def discover_outposts():

    network = get_component("outpost_network")

    if network is None:
        raise RuntimeError("Outpost Network unavailable")

    refs = network.outposts()
    home_ref = network.home()

    outposts = {}

    for ref in refs:

        outposts[ref.id] = {
            "id": ref.id,
            "name": ref.name,
        }

    if HOME_OUTPOST_ID not in outposts:

        outposts[HOME_OUTPOST_ID] = {
            "id": HOME_OUTPOST_ID,
            "name": home_ref.name,
        }

    return outposts, HOME_OUTPOST_ID


def scan_inventory(outpost_ids=None):

    scan_errors = []

    try:

        discovered_outposts, home_id = discover_outposts()

    except Exception as error:

        return {
            "success": False,
            "detected": 0,
            "scanned": 0,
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
            "scan_errors": [{
                "equipment_id": "outpost_network",
                "equipment_name": "Outpost Network",
                "error": str(error),
            }],
        }

    if outpost_ids is None:

        selected_ids = list(discovered_outposts.keys())

    else:

        selected_ids = list(dict.fromkeys(outpost_ids))

        for outpost_id in selected_ids:

            if outpost_id not in discovered_outposts:

                scan_errors.append({
                    "equipment_id": outpost_id,
                    "equipment_name": outpost_id,
                    "error": "Outpost not found in Outpost Network",
                })

        selected_ids = [
            outpost_id
            for outpost_id in selected_ids
            if outpost_id in discovered_outposts
        ]

    outpost_totals = {}

    for outpost_id in selected_ids:

        ref = discovered_outposts[outpost_id]

        outpost_totals[outpost_id] = create_outpost_entry(
            outpost_id,
            ref["name"]
        )

    equipment_list = []

    try:

        equipment_list = build_equipment_master(selected_ids)

    except Exception as error:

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

                outpost_totals[outpost_id] = create_outpost_entry(
                    outpost_id,
                    result["outpost_name"]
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

    if home_id in selected_ids:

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
        and home_id in outpost_totals
    ):

        home = outpost_totals[home_id]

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
        "physical_equipment": physical_equipment,
        "physical_totals": physical_totals,
        "global_inventory": global_inventory,
        "inventory_totals": inventory_totals,
        "outpost_totals": outpost_totals,
        "home_outpost_id": home_id,
        "discovered_outposts": list(discovered_outposts.keys()),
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
