# ==========================================
# STORAGE MANAGER
# EQUIPMENT SCANNERS v1.5
#
# DESIGN:
# - Scan storage equipment and inventory.
# - Preserve exact item stack properties.
# - Provide unified read-only inventory data.
# - Register equipment scanners through the registry.
# ==========================================

from .registry import register_equipment_type


def scan_storage_bin(equipment):

    storage = get_component(equipment["id"])

    stacks = []

    for stack in storage.stacks():

        if not stack.id or stack.count <= 0:
            continue

        stacks.append({
            "item_id": stack.id,
            "count": stack.count,
            "properties": stack.properties,
        })

    capacity = storage.get_capacity()
    space = storage.space()
    count = capacity - space

    return {
        "id": equipment["id"],
        "name": equipment["name"],
        "type": equipment["type"],
        "powered": equipment["powered"],
        "position": equipment["position"],
        "outpost_id": equipment["outpost_id"],
        "outpost_name": equipment["outpost_name"],
        "count": count,
        "capacity": capacity,
        "space": space,
        "fill_percent": storage.fill_percent(),
        "is_empty": storage.is_empty(),
        "material": storage.get_material(),
        "slot_count": 1,
        "empty_slots": 1 if storage.is_empty() else 0,
        "slot_capacity": capacity,
        "material_spaces": {},
        "duplicate_materials": [],
        "stacks": stacks,
    }


def scan_warehouse(equipment):

    warehouse = get_component(equipment["id"])
    slots = warehouse.slots()

    stacks = []
    material_spaces = {}
    material_slot_counts = {}
    duplicate_materials = []
    empty_slots = 0

    for slot_index, slot in enumerate(slots):

        item_id = slot.item
        count = slot.count
        capacity = slot.capacity
        properties = slot.properties

        if not item_id or count <= 0:

            empty_slots += 1
            continue

        stacks.append({
            "item_id": item_id,
            "count": count,
            "capacity": capacity,
            "properties": properties,
            "slot_index": slot_index,
        })

        if properties is None:

            material_spaces[item_id] = (
                material_spaces.get(item_id, 0)
                + max(0, capacity - count)
            )

            material_slot_counts[item_id] = (
                material_slot_counts.get(item_id, 0) + 1
            )

    for item_id, slot_count in material_slot_counts.items():

        if slot_count > 1:
            duplicate_materials.append(item_id)

    capacity = warehouse.capacity()
    count = warehouse.total()
    space = capacity - count

    return {
        "id": equipment["id"],
        "name": equipment["name"],
        "type": "warehouse",
        "powered": equipment["powered"],
        "position": equipment["position"],
        "outpost_id": equipment["outpost_id"],
        "outpost_name": equipment["outpost_name"],
        "count": count,
        "capacity": capacity,
        "space": space,
        "fill_percent": warehouse.fill_percent(),
        "is_empty": warehouse.is_empty(),
        "material": None,
        "slot_count": len(slots),
        "empty_slots": empty_slots,
        "slot_capacity": (
            slots[0].capacity if slots else 0
        ),
        "material_spaces": material_spaces,
        "duplicate_materials": duplicate_materials,
        "stacks": stacks,
    }


def scan_lead_cask(equipment):

    cask = get_component(equipment["id"])

    material = cask.material()
    capacity = cask.capacity()

    count = (
        cask.count(material)
        if material
        else 0
    )

    space = capacity - count

    stacks = []

    if material and count > 0:

        stacks.append({
            "item_id": material,
            "count": count,
            "properties": None,
        })

    return {
        "id": equipment["id"],
        "name": equipment["name"],
        "type": "lead_cask",
        "powered": equipment["powered"],
        "position": equipment["position"],
        "outpost_id": equipment["outpost_id"],
        "outpost_name": equipment["outpost_name"],
        "count": count,
        "capacity": capacity,
        "space": space,
        "fill_percent": (
            count / capacity * 100
            if capacity > 0 else 0
        ),
        "is_empty": count == 0,
        "material": material,
        "slot_count": 1,
        "empty_slots": 1 if count == 0 else 0,
        "slot_capacity": capacity,
        "material_spaces": {},
        "duplicate_materials": [],
        "stacks": stacks,
    }


def scan_global_inventory():

    inventory = get_component("inventory")

    stacks = []
    material_totals = {}

    for stack in inventory.stacks():

        item_id = stack.id
        count = stack.count

        if not item_id or count <= 0:
            continue

        properties = stack.properties

        stacks.append({
            "item_id": item_id,
            "count": count,
            "properties": properties,
        })

        material_totals[item_id] = (
            material_totals.get(item_id, 0)
            + count
        )

    used_slots = inventory.get_used()
    total_slots = inventory.get_size()

    total_count = sum(material_totals.values())

    return {
        "id": inventory.id,
        "name": inventory.name,
        "type": "inventory",
        "powered": True,
        "position": None,
        "outpost_id": None,
        "outpost_name": "Nocturna",
        "count": total_count,
        "capacity": total_slots,
        "space": total_slots - used_slots,
        "fill_percent": (
            used_slots / total_slots * 100
            if total_slots > 0 else 0
        ),
        "is_empty": used_slots == 0,
        "material": None,
        "slot_count": total_slots,
        "empty_slots": total_slots - used_slots,
        "slot_capacity": 0,
        "material_spaces": {},
        "duplicate_materials": [],
        "stacks": stacks,
        "material_totals": material_totals,
    }


register_equipment_type(
    "storage_bin",
    scan_storage_bin,
    transfer_source=True
)

register_equipment_type(
    "warehouse",
    scan_warehouse,
    transfer_source=True
)

register_equipment_type(
    "large_warehouse",
    scan_warehouse,
    transfer_source=True
)

register_equipment_type(
    "lead_cask",
    scan_lead_cask,
    transfer_source=True   
)


def scan_equipment(equipment):

    from .registry import get_equipment_scanner

    equipment_type = equipment["type"]

    scanner = get_equipment_scanner(equipment_type)

    if scanner is None:
        raise ValueError(
            "Unsupported equipment type: "
            + str(equipment_type)
        )

    return scanner(equipment)
