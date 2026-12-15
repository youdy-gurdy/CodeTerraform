# ==========================================
# INVENTORY TRANSFER v1.1
#
# DESIGN:
# - Transfer items between Inventory and Warehouses.
# - Support automatic source and destination selection.
# - Support partial and full transfers.
# ==========================================

from storage.core.query import get_outpost_inventory_snapshot
from storage.core.destinations import get_destination
from storage.logistics.transfer import execute_transfer


# ==========================================
# CONFIGURATION
# ==========================================

# W = Warehouse
# I = Nocturna Inventory
DESTINATION = "W"

ITEM_ID = "fabricator_upgrade_pack_mk2"

# Positive integer or "ALL"
QUANTITY = "ALL"


# ==========================================
# FIXED SETTINGS
# ==========================================

OUTPOST_ID = "outpost_home"


# ==========================================
# HELPERS
# ==========================================

def get_stack_item_id(stack):

    return stack.get(
        "item_id",
        stack.get("id")
    )


def get_item_variants(stacks, item_id):

    variants = []

    for stack in stacks:

        if get_stack_item_id(stack) != item_id:
            continue

        if stack.get("count", 0) <= 0:
            continue

        properties = stack.get("properties")

        if not any(
            entry == properties
            for entry in variants
        ):
            variants.append(properties)

    return variants


def get_matching_count(stacks, item_id, properties):

    total = 0

    for stack in stacks:

        if (
            get_stack_item_id(stack) == item_id
            and stack.get("properties") == properties
        ):
            total += stack.get("count", 0)

    return total


def detect_properties(stacks, item_id):

    variants = get_item_variants(
        stacks,
        item_id
    )

    if not variants:
        raise RuntimeError(
            "ITEM_NOT_FOUND: " + item_id
        )

    if len(variants) > 1:
        raise RuntimeError(
            "AMBIGUOUS_ITEM_PROPERTIES: "
            + item_id
            + " VARIANTS: "
            + str(variants)
        )

    return variants[0]


def resolve_quantity(source_count):

    if QUANTITY == "ALL":

        quantity = source_count

    elif (
        isinstance(QUANTITY, int)
        and not isinstance(QUANTITY, bool)
        and QUANTITY > 0
    ):

        quantity = QUANTITY

    else:

        raise RuntimeError(
            "INVALID_QUANTITY: " + str(QUANTITY)
        )

    if quantity <= 0:
        raise RuntimeError(
            "NO_TRANSFERABLE_ITEMS: " + ITEM_ID
        )

    if source_count < quantity:
        raise RuntimeError(
            "INSUFFICIENT_SOURCE_STOCK: "
            "AVAILABLE: "
            + str(source_count)
            + " REQUIRED: "
            + str(quantity)
        )

    return quantity


def get_home_warehouses(snapshot):

    warehouses = []

    for equipment in snapshot.get("equipment", []):

        if (
            equipment.get("outpost_id") == OUTPOST_ID
            and equipment.get("type") == "warehouse"
        ):
            warehouses.append(equipment)

    return warehouses


def get_warehouse_sources(
    warehouses,
    item_id,
    properties
):

    sources = []

    for warehouse in warehouses:

        count = get_matching_count(
            warehouse.get("stacks", []),
            item_id,
            properties
        )

        if count <= 0:
            continue

        sources.append({
            "equipment_id": warehouse.get("id"),
            "count": count,
        })

    # Lowest stock first.
    sources.sort(
        key=lambda entry: entry["count"]
    )

    return sources


def resolve_warehouse_destination(
    item_id,
    quantity,
    properties
):

    result = get_destination(
        OUTPOST_ID,
        item_id,
        quantity,
        properties,
        ("warehouse",)
    )

    if not isinstance(result, dict):
        raise RuntimeError(
            "INVALID_DESTINATION_RESULT: "
            + str(result)
        )

    allocated = result.get("allocated", 0)
    unallocated = result.get("unallocated", quantity)

    print(
        "TRANSFER_DESTINATION:",
        "ALLOCATED:", allocated,
        "UNALLOCATED:", unallocated,
        "REASON:", result.get("reason")
    )

    if (
        allocated != quantity
        or unallocated != 0
    ):
        raise RuntimeError(
            "DESTINATION_CAPACITY_INSUFFICIENT: "
            + str(result)
        )

    destinations = result.get("destinations", [])

    if (
        not isinstance(destinations, list)
        or len(destinations) != 1
    ):
        raise RuntimeError(
            "INVALID_DESTINATION_ALLOCATION: "
            + str(destinations)
        )

    destination = destinations[0]

    if destination.get("equipment_type") != "warehouse":
        raise RuntimeError(
            "WAREHOUSE_DESTINATION_REQUIRED: "
            + str(destination)
        )

    destination_id = destination.get("equipment_id")

    if not destination_id:
        raise RuntimeError(
            "DESTINATION_EQUIPMENT_ID_MISSING"
        )

    return destination_id


def execute_and_verify(
    source_id,
    destination_id,
    item_id,
    quantity,
    properties
):

    result = execute_transfer(
        source_id,
        destination_id,
        item_id,
        quantity,
        properties
    )

    if not isinstance(result, dict):
        raise RuntimeError(
            "INVALID_TRANSFER_RESULT: "
            + str(result)
        )

    status = result.get("status")
    moved = result.get("moved")

    print(
        "INVENTORY_TRANSFER_RESULT:",
        "SOURCE:", source_id,
        "TARGET:", destination_id,
        "STATUS:", status,
        "MOVED:", moved,
        "MESSAGE:", result.get("message")
    )

    if not result.get("success"):
        raise RuntimeError(
            "TRANSFER_FAILED: "
            + str(result)
        )

    if status != "completed":
        raise RuntimeError(
            "TRANSFER_NOT_COMPLETED: "
            + str(result)
        )

    if moved != quantity:
        raise RuntimeError(
            "TRANSFER_AMOUNT_MISMATCH: "
            "EXPECTED: "
            + str(quantity)
            + " MOVED: "
            + str(moved)
        )

    return moved


# ==========================================
# INVENTORY -> WAREHOUSE
# ==========================================

def transfer_to_warehouse(snapshot):

    inventory_stacks = snapshot.get(
        "nocturna_stacks",
        []
    )

    properties = detect_properties(
        inventory_stacks,
        ITEM_ID
    )

    source_count = get_matching_count(
        inventory_stacks,
        ITEM_ID,
        properties
    )

    quantity = resolve_quantity(source_count)

    print(
        "INVENTORY_TRANSFER_CHECK:",
        "SOURCE_COUNT:", source_count,
        "QUANTITY:", quantity,
        "PROPERTIES:", properties
    )

    destination_id = resolve_warehouse_destination(
        ITEM_ID,
        quantity,
        properties
    )

    print(
        "INVENTORY_TRANSFER_STARTED:",
        "SOURCE: inventory",
        "TARGET:", destination_id,
        "ITEM:", ITEM_ID,
        "QUANTITY:", quantity
    )

    moved = execute_and_verify(
        "inventory",
        destination_id,
        ITEM_ID,
        quantity,
        properties
    )

    print(
        "INVENTORY_TRANSFER_COMPLETED:",
        "DESTINATION: W",
        "ITEM:", ITEM_ID,
        "MOVED:", moved
    )


# ==========================================
# WAREHOUSE -> INVENTORY
# ==========================================

def transfer_to_inventory(snapshot):

    warehouses = get_home_warehouses(snapshot)

    if not warehouses:
        raise RuntimeError(
            "NO_WAREHOUSES_FOUND: " + OUTPOST_ID
        )

    warehouse_stacks = []

    for warehouse in warehouses:

        warehouse_stacks.extend(
            warehouse.get("stacks", [])
        )

    properties = detect_properties(
        warehouse_stacks,
        ITEM_ID
    )

    sources = get_warehouse_sources(
        warehouses,
        ITEM_ID,
        properties
    )

    source_count = sum(
        source["count"]
        for source in sources
    )

    quantity = resolve_quantity(source_count)

    print(
        "INVENTORY_TRANSFER_CHECK:",
        "WAREHOUSES:", len(sources),
        "SOURCE_COUNT:", source_count,
        "QUANTITY:", quantity,
        "PROPERTIES:", properties
    )

    remaining = quantity
    total_moved = 0

    for source in sources:

        if remaining <= 0:
            break

        source_id = source["equipment_id"]

        transfer_quantity = min(
            source["count"],
            remaining
        )

        print(
            "INVENTORY_TRANSFER_STARTED:",
            "SOURCE:", source_id,
            "TARGET: inventory",
            "ITEM:", ITEM_ID,
            "QUANTITY:", transfer_quantity
        )

        moved = execute_and_verify(
            source_id,
            "inventory",
            ITEM_ID,
            transfer_quantity,
            properties
        )

        total_moved += moved
        remaining -= moved

    if remaining != 0:
        raise RuntimeError(
            "TRANSFER_REMAINING_QUANTITY: "
            + str(remaining)
        )

    print(
        "INVENTORY_TRANSFER_COMPLETED:",
        "DESTINATION: I",
        "ITEM:", ITEM_ID,
        "MOVED:", total_moved
    )


# ==========================================
# TRANSFER
# ==========================================

def transfer_item():

    if DESTINATION not in ("W", "I"):
        raise RuntimeError(
            "INVALID_DESTINATION: "
            + str(DESTINATION)
        )

    snapshot = get_outpost_inventory_snapshot(OUTPOST_ID)

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
    ):
        raise RuntimeError(
            "INVENTORY_SCAN_FAILED: "
            + str(snapshot.get("errors", []))
        )

    if OUTPOST_ID not in snapshot.get(
        "discovered_outposts", []
    ):
        raise RuntimeError(
            "OUTPOST_NOT_FOUND: " + OUTPOST_ID
        )

    if DESTINATION == "W":

        transfer_to_warehouse(snapshot)

    else:

        transfer_to_inventory(snapshot)


# ==========================================
# EXECUTION
# ==========================================

try:

    transfer_item()

except Exception as error:

    print(
        "INVENTORY_TRANSFER_ERROR:",
        str(error)
    )