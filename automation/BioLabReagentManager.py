# ============================================================
# BIO LAB REAGENT MANAGER v1.0
#
# DESIGN:
# - Monitor reagent stocks in Home warehouses.
# - Buy 100 units when warehouse stock falls below 500.
# - Transfer purchased reagents from Nocturna Inventory.
# - Use Storage Manager for all item transfers.
# ============================================================

from storage.core.equipment import get_home_outpost_reference
from storage.core.query import get_outposts_snapshot
from storage.core.destinations import get_destination
from storage.logistics.transfer import execute_transfer


# ============================================================
# CONFIGURATION
# ============================================================

MATERIALS = (
    "alkaline_buffer",
    "cryo_solvent",
    "protein_marker",
    "chelating_agent",
    "enzyme_solution",
)

STOCK_THRESHOLD = 500
PURCHASE_QUANTITY = 100

POLL_INTERVAL = 60


# ============================================================
# INVENTORY
# ============================================================

def get_warehouse_stock(snapshot, outpost_id, item_id):

    total = 0

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != outpost_id:
            continue

        if equipment.get("type") != "warehouse":
            continue

        for stack in equipment.get("stacks", []):

            if (
                stack.get("item_id") == item_id
                and stack.get("properties") is None
            ):
                total += stack.get("count", 0)

    return total


def get_inventory_stock(snapshot, item_id):

    total = 0

    for stack in snapshot.get("nocturna_stacks", []):

        if (
            stack.get("item_id") == item_id
            and stack.get("properties") is None
        ):
            total += stack.get("count", 0)

    return total


# ============================================================
# DESTINATION
# ============================================================

def resolve_warehouse_destination(
    outpost_id,
    item_id,
    snapshot
):

    result = get_destination(
        outpost_id,
        item_id,
        PURCHASE_QUANTITY,
        None,
        ("warehouse",),
        snapshot
    )

    if not isinstance(result, dict):
        return None

    if (
        result.get("allocated") != PURCHASE_QUANTITY
        or result.get("unallocated") != 0
    ):
        return None

    destinations = result.get("destinations", [])

    if len(destinations) != 1:
        return None

    destination = destinations[0]

    if destination.get("equipment_type") != "warehouse":
        return None

    return destination.get("equipment_id")


# ============================================================
# PURCHASE
# ============================================================

def purchase_reagent(shop, item_id):

    result = shop.buy(
        item_id,
        PURCHASE_QUANTITY
    )

    print(
        "REAGENT PURCHASE:",
        item_id,
        "STATUS:",
        result.status,
        "MESSAGE:",
        result.message
    )

    return result.status == "ok"


# ============================================================
# TRANSFER
# ============================================================

def transfer_reagent(
    item_id,
    destination_id
):

    result = execute_transfer(
        "inventory",
        destination_id,
        item_id,
        PURCHASE_QUANTITY,
        None
    )

    print(
        "REAGENT TRANSFER:",
        item_id,
        "DESTINATION:",
        destination_id,
        "STATUS:",
        result.get("status"),
        "MOVED:",
        result.get("moved"),
        "MESSAGE:",
        result.get("message")
    )

    return (
        result.get("success")
        and result.get("status") == "completed"
        and result.get("moved") == PURCHASE_QUANTITY
    )


# ============================================================
# REPLENISHMENT
# ============================================================

def replenish_reagent(
    shop,
    outpost_id,
    item_id
):

    snapshot = get_outposts_snapshot([
        outpost_id
    ])

    if (
        not snapshot.get("success")
        or snapshot.get("errors")
        or outpost_id not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "REAGENT STOCK SCAN FAILED:",
            item_id,
            snapshot.get("errors", [])
        )

        return

    warehouse_stock = get_warehouse_stock(
        snapshot,
        outpost_id,
        item_id
    )

    if warehouse_stock >= STOCK_THRESHOLD:
        return

    print(
        "REAGENT STOCK LOW:",
        item_id,
        "WAREHOUSE:",
        warehouse_stock
    )

    destination_id = resolve_warehouse_destination(
        outpost_id,
        item_id,
        snapshot
    )

    if destination_id is None:

        print(
            "REAGENT WAREHOUSE CAPACITY UNAVAILABLE:",
            item_id
        )

        return

    inventory_stock = get_inventory_stock(
        snapshot,
        item_id
    )

    if inventory_stock < PURCHASE_QUANTITY:

        if not purchase_reagent(
            shop,
            item_id
        ):
            return

    transfer_reagent(
        item_id,
        destination_id
    )


# ============================================================
# MAIN
# ============================================================

def main():

    outpost = get_home_outpost_reference()

    if outpost is None:
        raise RuntimeError("Home outpost unavailable")

    outpost_id = outpost.id

    shop = get_component("shop")

    if shop is None:
        raise RuntimeError("Shop component unavailable")

    print(
        "BIO REAGENT STOCK CONTROLLER START:",
        "HOME:",
        outpost_id
    )

    while True:

        for item_id in MATERIALS:

            try:

                replenish_reagent(
                    shop,
                    outpost_id,
                    item_id
                )

            except Exception as error:

                print(
                    "REAGENT REPLENISHMENT ERROR:",
                    item_id,
                    str(error)
                )

        sleep(POLL_INTERVAL)


main()