# ==========================================
# HOME CARRIER v1.0
#
# DESIGN:
# - Select Nocturna Inventory or Home storage as destination.
# - Deliver existing cargo first on startup.
# - Select the nearest sufficient source Outpost.
# - Collect all requested items before returning Home.

# ==========================================

from storage.integrations.pioneer import pickup_from_outpost
from storage.logistics.transfer import execute_transfer
from storage.core.query import get_outposts_snapshot
from storage.core.destinations import get_destinations
from storage.core.equipment import get_home_outpost_reference
from transport.pioneer.navigation import travel_to, return_to_base


# ==========================================
# CONFIGURATION
# ==========================================

# I = Nocturna Inventory
# W = Home Warehouse / Storage Bin
DESTINATION = "I"

# Only these Outposts are searched.
SOURCE_OUTPOSTS = [
    "outpost_8",
    "outpost_10",
    "outpost_17",
]

ITEMS = [
    # {"item_id": "smelter_upgrade_pack_mk2", "quantity": 5},
    # {"item_id": "fabricator_upgrade_pack_mk2", "quantity": 3},
    # {"item_id": "electric_thruster", "quantity": 1},
    # {"item_id": "battery_pack", "quantity": 1},
    # {"item_id": "cargo_pod_large", "quantity": 3},
    {"item_id": "drone_large", "quantity": 1},
    # {"item_id": "drone_station_kit_large", "quantity": 1},
    # {"item_id": "drone_service_station_kit", "quantity": 1},
    # {"item_id": "plant_terraformer_kit", "quantity": 1},
]

ARRIVAL_DISTANCE = 2
TRAVEL_THROTTLE = 1.0


# ==========================================
# VALIDATION
# ==========================================

def validate_items():

    if DESTINATION not in ("I", "W"):
        print("Invalid destination:", DESTINATION)
        return False

    if not isinstance(ITEMS, list) or not ITEMS:
        print("Invalid item list")
        return False

    if SOURCE_OUTPOSTS != [
        "outpost_8",
        "outpost_10",
        "outpost_17",
    ]:
        print("Invalid source Outpost configuration")
        return False

    if len(set(SOURCE_OUTPOSTS)) != len(SOURCE_OUTPOSTS):
        print("Duplicate source Outpost ID")
        return False

    seen = set()

    for index, item in enumerate(ITEMS):

        if not isinstance(item, dict):
            print("Invalid item configuration:", index)
            return False

        item_id = item.get("item_id")
        quantity = item.get("quantity")

        if not isinstance(item_id, str) or not item_id:
            print("Invalid item ID:", index)
            return False

        if item_id in seen:
            print("Duplicate item ID:", item_id)
            return False

        seen.add(item_id)

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            print("Invalid quantity:", item_id)
            return False

    return True


# ==========================================
# CARGO VARIANTS
# ==========================================

def get_cargo_variants(pioneer):

    variants = []

    for stack in pioneer.cargo.stacks():

        if stack.count <= 0:
            continue

        item_id = stack.id
        properties = stack.properties
        existing = None

        for variant in variants:

            if (
                variant["item_id"] == item_id
                and variant["properties"] == properties
            ):
                existing = variant
                break

        if existing is None:

            variants.append({
                "item_id": item_id,
                "properties": properties,
                "quantity": stack.count,
            })

        else:

            existing["quantity"] += stack.count

    return variants


# ==========================================
# SOURCE SELECTION
# ==========================================

def select_source_outpost(
    snapshot,
    pioneer,
    item_id,
    quantity
):

    stocks = []

    scanned_outposts = snapshot.get(
        "scanned_outposts",
        []
    )

    for equipment in snapshot.get("equipment", []):

        if equipment.get("type") != "warehouse":
            continue

        outpost_id = equipment.get("outpost_id")

        if outpost_id not in SOURCE_OUTPOSTS:
            continue

        if outpost_id not in scanned_outposts:
            continue

        equipment_id = equipment.get("id")

        for stack in equipment.get("stacks", []):

            if (
                stack.get("item_id") != item_id
                or stack.get("count", 0) <= 0
            ):
                continue

            properties = stack.get("properties")
            existing = None

            for stock in stocks:

                if (
                    stock["outpost_id"] == outpost_id
                    and stock["properties"] == properties
                ):
                    existing = stock
                    break

            if existing is None:

                stocks.append({
                    "outpost_id": outpost_id,
                    "properties": properties,
                    "available": stack.get("count", 0),
                    "equipment_slots": {
                        equipment_id: 1
                    },
                })

            else:

                existing["available"] += stack.get(
                    "count", 0
                )

                existing["equipment_slots"][equipment_id] = (
                    existing["equipment_slots"].get(
                        equipment_id, 0
                    ) + 1
                )

    viable = {}

    for stock in stocks:

        if stock["available"] < quantity:
            continue

        outpost_id = stock["outpost_id"]

        viable.setdefault(
            outpost_id,
            []
        ).append(stock)

    candidates = []

    for outpost_id, variants in viable.items():

        if len(variants) != 1:
            print(
                "Skipping ambiguous item variants:",
                outpost_id,
                item_id
            )
            continue

        selected_stock = variants[0]

        duplicate_slot = False

        for slot_count in selected_stock[
            "equipment_slots"
        ].values():

            if slot_count > 1:
                duplicate_slot = True
                break

        if duplicate_slot:

            print(
                "Skipping duplicate source slots:",
                outpost_id,
                item_id
            )
            continue

        outpost = get_component(outpost_id)

        if outpost is None:
            print("Source Outpost unavailable:", outpost_id)
            continue

        coords = outpost.coords()

        distance = pioneer.nav.get_distance_to(
            coords[0],
            coords[1]
        )

        candidates.append({
            "outpost_id": outpost_id,
            "properties": selected_stock["properties"],
            "available": selected_stock["available"],
            "coords": coords,
            "distance": distance,
        })

    if not candidates:
        return None

    candidates.sort(
        key=lambda source: (
            source["distance"],
            source["outpost_id"]
        )
    )

    selected = candidates[0]

    print("Automatic source selected:")
    print("Outpost:", selected["outpost_id"])
    print("Distance:", round(selected["distance"], 2))
    print("Available:", selected["available"])

    return selected


# ==========================================
# PICKUP PLAN
# ==========================================

def build_pickup_plan(
    snapshot,
    pioneer
):

    groups = {}
    total_requested = 0

    for item in ITEMS:

        item_id = item["item_id"]
        quantity = item["quantity"]

        source = select_source_outpost(
            snapshot,
            pioneer,
            item_id,
            quantity
        )

        if source is None:

            print("No suitable source Outpost:", item_id)
            return None

        outpost_id = source["outpost_id"]

        if outpost_id not in groups:

            groups[outpost_id] = {
                "outpost_id": outpost_id,
                "coords": source["coords"],
                "items": [],
            }

        groups[outpost_id]["items"].append({
            "item_id": item_id,
            "quantity": quantity,
            "properties": source["properties"],
        })

        total_requested += quantity

    return {
        "groups": list(groups.values()),
        "total_requested": total_requested,
    }


# ==========================================
# HOME DELIVERY
# ==========================================

def deliver_cargo_to_home(
    pioneer,
    pioneer_id,
    home_outpost_id
):

    variants = get_cargo_variants(pioneer)

    if not variants:
        print("No cargo to deliver")
        return True, 0, {}, []

    destination_plan = []

    if DESTINATION == "I":

        for variant in variants:

            destination_plan.append({
                "item_id": variant["item_id"],
                "properties": variant["properties"],
                "quantity": variant["quantity"],
                "destinations": [{
                    "equipment_id": "inventory",
                    "quantity": variant["quantity"],
                }],
            })

    elif DESTINATION == "W":

        snapshot = get_outposts_snapshot([
            home_outpost_id
        ])

        if (
            not isinstance(snapshot, dict)
            or not snapshot.get("success")
            or snapshot.get("errors")
            or home_outpost_id not in snapshot.get(
                "scanned_outposts", []
            )
        ):
            print("Home storage inventory scan failed")
            if isinstance(snapshot, dict):
                print("Scan errors:", snapshot.get("errors", []))
            return False, 0, {}, []

        requests = []

        for variant in variants:

            requests.append({
                "item_id": variant["item_id"],
                "quantity": variant["quantity"],
                "properties": variant["properties"],
            })

        allocation = get_destinations(
            home_outpost_id,
            requests,
            snapshot=snapshot
        )

        if not allocation.get("success"):

            print("Home storage allocation failed")
            print("Reason:", allocation.get("reason"))

            for item in allocation.get("items", []):

                if item.get("unallocated", 0) > 0:
                    print(
                        "Unallocated:",
                        item.get("item_id"),
                        item.get("unallocated")
                    )

            return False, 0, {}, []

        allocated_items = allocation.get("items", [])

        if len(allocated_items) != len(variants):
            print("Invalid Home storage allocation result")
            return False, 0, {}, []

        for index, variant in enumerate(variants):

            item_allocation = allocated_items[index]

            if (
                item_allocation.get("item_id")
                != variant["item_id"]
                or item_allocation.get("properties")
                != variant["properties"]
                or item_allocation.get("unallocated", 0) != 0
            ):
                print(
                    "Home storage allocation mismatch:",
                    variant["item_id"]
                )
                return False, 0, {}, []

            destination_plan.append({
                "item_id": variant["item_id"],
                "properties": variant["properties"],
                "quantity": variant["quantity"],
                "destinations": item_allocation.get(
                    "destinations", []
                ),
            })

    else:

        print("Invalid transfer destination:", DESTINATION)
        return False, 0, {}, []

    moved_total = 0
    moved_by_item = {}
    results = []

    for item_plan in destination_plan:

        item_id = item_plan["item_id"]
        properties = item_plan["properties"]
        requested = item_plan["quantity"]
        item_moved = 0

        for destination in item_plan["destinations"]:

            destination_id = destination.get("equipment_id")
            quantity = destination.get("quantity", 0)

            if (
                not isinstance(destination_id, str)
                or not destination_id
                or not isinstance(quantity, int)
                or isinstance(quantity, bool)
                or quantity <= 0
            ):
                print("Invalid delivery destination:", item_id)
                return (
                    False,
                    moved_total,
                    moved_by_item,
                    results
                )

            result = execute_transfer(
                pioneer_id,
                destination_id,
                item_id,
                quantity,
                properties
            )

            moved = result.get("moved", 0)

            if (
                isinstance(moved, int)
                and not isinstance(moved, bool)
            ):
                moved_total += moved
                item_moved += moved

                moved_by_item[item_id] = (
                    moved_by_item.get(item_id, 0)
                    + moved
                )

            results.append({
                "item_id": item_id,
                "properties": properties,
                "destination_id": destination_id,
                "quantity": quantity,
                "moved": moved,
                "result": result,
            })

            print("Home delivery:", item_id)
            print("Destination:", destination_id)
            print("Requested:", quantity)
            print("Moved:", moved)
            print("Status:", result.get("status"))

            if (
                not result.get("success")
                or moved != quantity
            ):
                print("Home delivery failed:", item_id)

                return (
                    False,
                    moved_total,
                    moved_by_item,
                    results
                )

        if item_moved != requested:

            print("Item delivery quantity mismatch:", item_id)
            print("Expected:", requested)
            print("Actual:", item_moved)

            return (
                False,
                moved_total,
                moved_by_item,
                results
            )

    return (
        True,
        moved_total,
        moved_by_item,
        results
    )


# ==========================================
# HOME NAVIGATION
# ==========================================

def return_home(
    pioneer,
    home_coords
):

    return_to_base(
        pioneer,
        home_coords[0],
        home_coords[1],
        throttle=TRAVEL_THROTTLE
    )

    distance = pioneer.nav.get_distance_to(
        home_coords[0],
        home_coords[1]
    )

    if distance > ARRIVAL_DISTANCE:

        print("Home Outpost not reached")
        print("Remaining distance:", round(distance, 2))
        return False

    return True


# ==========================================
# INVENTORY SNAPSHOT
# ==========================================

def get_collection_snapshot(home_outpost_id):

    scan_outposts = []

    for outpost_id in SOURCE_OUTPOSTS + [
        home_outpost_id
    ]:

        if outpost_id not in scan_outposts:
            scan_outposts.append(outpost_id)

    try:

        snapshot = get_outposts_snapshot(
            scan_outposts
        )

    except Exception as error:

        print("Inventory scan exception:", error)
        return None

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
    ):
        print("Inventory scan failed")

        if isinstance(snapshot, dict):
            print("Scan errors:", snapshot.get("errors", []))

        return None

    scanned_outposts = snapshot.get(
        "scanned_outposts",
        []
    )

    for outpost_id in scan_outposts:

        if outpost_id not in scanned_outposts:
            print("Outpost scan incomplete:", outpost_id)
            return None

    if snapshot.get("home_outpost_id") != home_outpost_id:
        print("Home Outpost could not be identified in snapshot")
        return None

    return snapshot


# ==========================================
# MAIN
# ==========================================

def run():

    pioneer = self
    pioneer_id = pioneer.id

    print("=== HOME CARRIER v1.8 ===")
    print("Pioneer:", pioneer_id)
    print("Destination:", DESTINATION)
    print("Source Outposts:", SOURCE_OUTPOSTS)
    print("Item count:", len(ITEMS))
    print("Travel throttle:", TRAVEL_THROTTLE)

    if not validate_items():
        return False

    if pioneer.status() != "idle":
        print("Pioneer is not idle:", pioneer.status())
        return False

    cargo_capacity = pioneer.cargo.capacity()

    if (
        not isinstance(cargo_capacity, int)
        or isinstance(cargo_capacity, bool)
        or cargo_capacity <= 0
    ):
        print("Invalid Pioneer cargo capacity")
        return False

    # ==========================================
    # DYNAMIC HOME OUTPOST
    # ==========================================

    try:

        home_ref = get_home_outpost_reference()

    except Exception as error:

        print("Home Outpost lookup failed:", error)
        return False

    if home_ref is None:

        print("Home Outpost reference unavailable")
        return False

    home_outpost_id = home_ref.id

    if (
        not isinstance(home_outpost_id, str)
        or not home_outpost_id
    ):
        print("Invalid Home Outpost ID")
        return False

    home_coords = home_ref.coords()

    print("Home Outpost:", home_outpost_id)
    print("Cargo capacity:", cargo_capacity)

    # ==========================================
    # STARTUP CARGO RECOVERY
    # ==========================================

    startup_cargo_count = pioneer.cargo.count()

    if startup_cargo_count > 0:

        print("==========================================")
        print("STARTUP CARGO DETECTED:", startup_cargo_count)
        print("Returning Home before new collection")

        if not return_home(
            pioneer,
            home_coords
        ):
            return False

        print("=== STARTUP HOME DELIVERY ===")

        delivered, moved_total, moved_by_item, results = (
            deliver_cargo_to_home(
                pioneer,
                pioneer_id,
                home_outpost_id
            )
        )

        print("Startup cargo delivered:", moved_total)

        if not delivered:

            print("Startup cargo delivery incomplete")
            return False

        remaining_cargo = pioneer.cargo.count()

        if remaining_cargo > 0:

            print(
                "Cargo remains after startup delivery:",
                remaining_cargo
            )

            return False

        print("Startup cargo delivery completed")

    else:

        print("Startup cargo is empty")

    # ==========================================
    # INVENTORY SCAN
    # ==========================================

    snapshot = get_collection_snapshot(
        home_outpost_id
    )

    if snapshot is None:
        return False

    # ==========================================
    # BUILD COMPLETE PICKUP PLAN
    # ==========================================

    plan = build_pickup_plan(
        snapshot,
        pioneer
    )

    if plan is None:
        print("Pickup planning failed")
        return False

    total_requested = plan["total_requested"]
    groups = plan["groups"]

    print("Total requested:", total_requested)
    print("Source Outpost count:", len(groups))

    if total_requested > cargo_capacity:

        print("Cargo capacity insufficient for one complete run.")
        print("Required:", total_requested)
        print("Capacity:", cargo_capacity)

        return False

    print("=== PICKUP PLAN ===")

    for group in groups:

        print("Outpost:", group["outpost_id"])

        for item in group["items"]:

            print(
                "  ",
                item["item_id"],
                ":",
                item["quantity"]
            )

    # ==========================================
    # COLLECT ALL ITEMS
    # ==========================================

    pickup_success = True
    pending_groups = list(groups)

    while pending_groups:

        for group in pending_groups:

            coords = group["coords"]

            group["distance"] = pioneer.nav.get_distance_to(
                coords[0],
                coords[1]
            )

        pending_groups.sort(
            key=lambda group: (
                group["distance"],
                group["outpost_id"]
            )
        )

        group = pending_groups.pop(0)

        outpost_id = group["outpost_id"]
        coords = group["coords"]

        print("==========================================")
        print("VISITING OUTPOST:", outpost_id)
        print("Items to collect:", len(group["items"]))

        travel_to(
            pioneer,
            coords[0],
            coords[1],
            throttle=TRAVEL_THROTTLE
        )

        distance = pioneer.nav.get_distance_to(
            coords[0],
            coords[1]
        )

        if distance > ARRIVAL_DISTANCE:

            print("Source Outpost not reached:", outpost_id)
            print("Remaining distance:", round(distance, 2))
            pickup_success = False
            break

        for item in group["items"]:

            item_id = item["item_id"]
            quantity = item["quantity"]
            properties = item["properties"]

            print("------------------------------------------")
            print("PICKUP:", item_id)
            print("Quantity:", quantity)

            pickup = pickup_from_outpost(
                outpost_id,
                item_id,
                quantity,
                pioneer_id=pioneer_id,
                properties=properties
            )

            print("Pickup status:", pickup.get("status"))
            print("Pickup message:", pickup.get("message"))
            print("Pickup moved:", pickup.get("moved"))

            if (
                not pickup.get("success")
                or pickup.get("moved") != quantity
            ):

                print("Pickup failed:", item_id)
                pickup_success = False
                break

        if not pickup_success:
            break

        print("Outpost collection completed:", outpost_id)

    # ==========================================
    # RETURN HOME
    # ==========================================

    print("==========================================")
    print("Returning to Home Outpost")

    if not return_home(
        pioneer,
        home_coords
    ):
        return False

    # ==========================================
    # DELIVER ALL CARGO
    # ==========================================

    print("==========================================")
    print("=== HOME DELIVERY ===")

    delivered, moved_total, moved_by_item, results = (
        deliver_cargo_to_home(
            pioneer,
            pioneer_id,
            home_outpost_id
        )
    )

    print("Total delivered:", moved_total)

    for item in ITEMS:

        item_id = item["item_id"]

        print(
            item_id,
            ":",
            moved_by_item.get(item_id, 0),
            "/",
            item["quantity"]
        )

    if not delivered:
        print("Home delivery incomplete")
        return False

    remaining_cargo = pioneer.cargo.count()

    if remaining_cargo > 0:

        print("Cargo remains after Home delivery:", remaining_cargo)
        return False

    if not pickup_success:

        print("Collection stopped before all items were collected.")
        return False

    if moved_total != total_requested:

        print("Unexpected total delivery quantity")
        print("Expected:", total_requested)
        print("Actual:", moved_total)

        return False

    for item in ITEMS:

        item_id = item["item_id"]

        if moved_by_item.get(item_id, 0) != item["quantity"]:

            print("Item delivery incomplete:", item_id)
            return False

    # ==========================================
    # COMPLETION
    # ==========================================

    print("=== HOME CARRIER COMPLETED ===")
    print("Pioneer:", pioneer_id)
    print("Destination:", DESTINATION)
    print("Items delivered:", len(ITEMS))
    print("Total delivered:", moved_total)

    return True


run()
