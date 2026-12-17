# ==========================================
# ORE COLLECTION
# Multi-drill ore collection
#
# DESIGN:
# - Receive drone-specific drill targets.
# - Select the lowest-inventory ore with sufficient warehouse capacity.
# - Load up to MAX_LOAD.
# - Recharge at the drone service station.
# - Deliver to the outpost drone station.
# - Reuse inventory snapshots during capacity checks.
# - Request Depot permission before unloading.
# ==========================================

from storage.core.destinations import get_destination
from storage.core.query import (
    get_outposts_snapshot,
    get_outpost_counts,
)

from transport.drone import cargo
from transport.drone import navigation
from transport.drone import service
from transport.drone import client
from transport.drone.status import is_stalled


DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
)

MAX_LOAD = 200
THROTTLE = 1
POLL_INTERVAL = 5


# ==========================================
# INVENTORY SNAPSHOT
# ==========================================

def get_inventory_snapshot(outpost_id):

    try:
        snapshot = get_outposts_snapshot([outpost_id])

    except Exception as error:
        print("INVENTORY SCAN FAILED:", error)
        return None

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success", False)
        or snapshot.get("errors")
    ):
        errors = (
            snapshot.get("errors")
            if isinstance(snapshot, dict)
            else "INVALID SNAPSHOT"
        )

        print("INVENTORY SCAN FAILED:", errors)
        return None

    return snapshot


# ==========================================
# STATION INVENTORY
# ==========================================

def get_stack_value(stack, key, default=None):

    try:
        return getattr(stack, key)
    except Exception:
        return default


def get_station_material_count(station, item_id):

    try:
        stacks = station.output.stacks()

    except Exception:
        return None

    total = 0

    for stack in stacks:

        stack_item = get_stack_value(stack, "id")

        if stack_item is None:
            stack_item = get_stack_value(stack, "item_id")

        count = get_stack_value(stack, "count", 0)

        if stack_item != item_id:
            continue

        if not isinstance(count, int) or count < 0:
            return None

        total += count

    return total


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_components(outpost_id, drill_targets):

    if not drill_targets:
        print("DRILL TARGETS ARE EMPTY")
        return None, None, None

    outpost = get_component(outpost_id)

    if outpost is None:
        print("OUTPOST NOT FOUND:", outpost_id)
        return None, None, None

    drills = {}

    for item_id, drill_id in drill_targets:

        if item_id in drills:
            print("DUPLICATE ORE TARGET:", item_id)
            return None, None, None

        drill = get_component(drill_id)

        if drill is None:
            print("DRILL NOT FOUND:", drill_id)
            return None, None, None

        site = drill.site()

        if site is None:
            print("DRILL HAS NO MINING SITE:", drill_id)
            return None, None, None

        if site.item_id != item_id:
            print(
                "DRILL ITEM MISMATCH:",
                drill_id,
                "EXPECTED:",
                item_id,
                "ACTUAL:",
                site.item_id
            )
            return None, None, None

        drills[item_id] = drill

    station_refs = []

    for station_type in DRONE_STATION_TYPES:

        for ref in outpost.buildings(station_type):
            station_refs.append(ref)

    if len(station_refs) != 1:

        print(
            "INVALID DRONE STATION COUNT:",
            len(station_refs)
        )

        for ref in station_refs:
            print("FOUND DRONE STATION REF:", ref.id)

        return None, None, None

    station = get_component(station_refs[0].id)

    if station is None:
        print(
            "DRONE STATION COMPONENT NOT FOUND:",
            station_refs[0].id
        )
        return None, None, None

    if station.type_id not in DRONE_STATION_TYPES:
        print("INVALID DRONE STATION TYPE:", station.type_id)
        return None, None, None

    print("DRONE STATION:", station.id)
    print("DRONE STATION TYPE:", station.type_id)

    service_refs = outpost.buildings("drone_service_station")

    if len(service_refs) != 1:
        print("INVALID SERVICE STATION COUNT:", len(service_refs))
        return None, None, None

    service_station = get_component(service_refs[0].id)

    if (
        service_station is None
        or service_station.type_id != "drone_service_station"
    ):
        print("SERVICE STATION NOT FOUND")
        return None, None, None

    return drills, station, service_station


# ==========================================
# WAREHOUSE CAPACITY
# ==========================================

def has_ore_capacity(outpost_id, item_id, snapshot):

    if snapshot is None:
        return False

    try:
        result = get_destination(
            outpost_id,
            item_id,
            MAX_LOAD,
            None,
            ("warehouse",),
            snapshot=snapshot
        )

    except Exception:
        return False

    if not isinstance(result, dict):
        return False

    return (
        result.get("success", False)
        and result.get("allocated", 0) >= MAX_LOAD
        and result.get("unallocated", MAX_LOAD) == 0
    )


def has_any_ore_capacity(outpost_id, drill_targets, snapshot):

    if snapshot is None:
        return False

    for item_id, drill_id in drill_targets:

        if has_ore_capacity(outpost_id, item_id, snapshot):
            print("WAREHOUSE CAPACITY AVAILABLE:", item_id)
            return True

    return False


def wait_for_any_ore_capacity(drone, outpost_id, drill_targets):

    print("WAITING FOR 200 ORE CAPACITY")

    drone.set_status("Waiting for 200 ore warehouse capacity")

    while True:

        if is_stalled(drone):
            print("CAPACITY WAIT STOPPED:", drone.status())
            return False

        snapshot = get_inventory_snapshot(outpost_id)

        if has_any_ore_capacity(
            outpost_id,
            drill_targets,
            snapshot
        ):
            print("WAREHOUSE CAPACITY READY")
            return True

        sleep(POLL_INTERVAL)


def has_warehouse_capacity(
    drone,
    station,
    outpost_id,
    item_id,
    snapshot
):

    if snapshot is None:
        return False

    cargo_count = cargo.count(drone, item_id)

    if cargo_count <= 0:
        return True

    station_count = get_station_material_count(station, item_id)

    if station_count is None:
        return False

    required_count = cargo_count + station_count

    try:
        result = get_destination(
            outpost_id,
            item_id,
            required_count,
            None,
            ("warehouse",),
            snapshot=snapshot
        )

    except Exception:
        return False

    if not isinstance(result, dict):
        return False

    allocated = result.get("allocated", 0)
    unallocated = result.get("unallocated", required_count)

    return (
        result.get("success", False)
        and allocated == required_count
        and unallocated == 0
    )


def wait_for_warehouse_capacity(
    drone,
    station,
    outpost_id,
    item_id
):

    while True:

        if is_stalled(drone):
            print("CAPACITY WAIT STOPPED:", drone.status())
            return False

        snapshot = get_inventory_snapshot(outpost_id)

        if has_warehouse_capacity(
            drone,
            station,
            outpost_id,
            item_id,
            snapshot
        ):
            print("WAREHOUSE CAPACITY AVAILABLE:", item_id)
            return True

        drone.set_status("Waiting for warehouse capacity")

        sleep(POLL_INTERVAL)


# ==========================================
# TARGET SELECTION
# ==========================================

def select_target(drills, outpost_id, drill_targets):

    item_ids = [
        item_id
        for item_id, drill_id in drill_targets
    ]

    snapshot = get_inventory_snapshot(outpost_id)

    if snapshot is None:
        return None, None, None

    counts = get_outpost_counts(
        outpost_id,
        item_ids,
        snapshot
    )

    if not isinstance(counts, dict):
        print("INVALID INVENTORY COUNTS")
        return None, None, None

    selected_item = None
    selected_drill = None
    selected_count = None

    for item_id, drill_id in drill_targets:

        if not has_ore_capacity(
            outpost_id,
            item_id,
            snapshot
        ):
            print("ORE SKIPPED (CAPACITY BELOW 200):", item_id)
            continue

        count = counts.get(item_id, 0)

        if not isinstance(count, (int, float)) or count < 0:
            print("INVALID INVENTORY COUNT:", item_id, count)
            return None, None, None

        print("ORE STOCK:", item_id, count)

        if selected_count is None or count < selected_count:
            selected_item = item_id
            selected_drill = drill_id
            selected_count = count

    if selected_item is None:
        print("NO ORE WITH 200 WAREHOUSE CAPACITY")
        return None, None, None

    if selected_item not in drills:
        print("SELECTED DRILL NOT AVAILABLE:", selected_drill)
        return None, None, None

    print(
        "SELECTED ORE:",
        selected_item,
        "STOCK:",
        selected_count,
        "DRILL:",
        selected_drill
    )

    return selected_item, selected_drill, selected_count


# ==========================================
# MATERIAL LOADING
# ==========================================

def load_material(drone, drill, item_id):

    output_count = drill.output.count()

    if output_count <= 0:
        return 0

    current_count = cargo.count(drone, item_id)
    remaining_limit = MAX_LOAD - current_count

    if remaining_limit <= 0:
        return 0

    cargo_space = cargo.space_for(drone, item_id)

    load_count = min(
        output_count,
        cargo_space,
        remaining_limit
    )

    if load_count <= 0:
        return 0

    return cargo.load(drone, item_id, load_count)


# ==========================================
# CARGO DELIVERY
# ==========================================

def unload_material(drone, item_id):

    while True:

        remaining = cargo.count(drone, item_id)

        if remaining <= 0:
            return True

        moved = cargo.unload(
            drone,
            item_id,
            remaining
        )

        after = cargo.count(drone, item_id)

        if after <= 0:
            return True

        if moved <= 0 or after >= remaining:
            print(
                "ORE UNLOAD MADE NO PROGRESS:",
                item_id,
                "REMAINING:",
                after
            )
            return False


def deliver_at_station(
    drone,
    station,
    outpost_id,
    drill_targets,
    item_id
):

    if cargo.count(drone, item_id) <= 0:
        return True

    if not service.undock(drone, POLL_INTERVAL):
        print("SERVICE STATION UNDOCK FAILED")
        return False

    if not wait_for_warehouse_capacity(
        drone,
        station,
        outpost_id,
        item_id
    ):
        return False

    if not navigation.travel_to_station(
        drone,
        station.id,
        THROTTLE,
        POLL_INTERVAL
    ):
        print("DRONE STATION TRAVEL FAILED:", drone.status())
        return False

    drone.set_status("Waiting for Depot unload permission")

    if not client.unload_with_permission(
        drone,
        station.id,
        lambda: unload_material(drone, item_id),
        POLL_INTERVAL
    ):
        print("DELIVERY FAILED:", item_id)
        return False

    print("DELIVERY COMPLETED:", item_id)

    drone.set_status("Waiting for depot transfer")
    print("WAITING FOR DEPOT TRANSFER: 25 seconds")
    sleep(25)

    return wait_for_any_ore_capacity(
        drone,
        outpost_id,
        drill_targets
    )


# ==========================================
# CARGO STATE
# ==========================================

def get_loaded_item(drone, drill_targets):

    for item_id, drill_id in drill_targets:

        if cargo.count(drone, item_id) > 0:
            return item_id

    return None


# ==========================================
# MAIN
# ==========================================

def run(drone, outpost_id, drill_targets):

    if not isinstance(drill_targets, (tuple, list)) or not drill_targets:
        print("INVALID DRILL TARGETS")
        return

    print("DRONE COLLECTOR START")
    print("OUTPOST:", outpost_id)
    print("DRILL TARGETS:", drill_targets)
    print("MAX LOAD:", MAX_LOAD)

    drills, station, service_station = resolve_components(
        outpost_id,
        drill_targets
    )

    if drills is None:
        print("COMPONENT RESOLUTION FAILED")
        return

    if not service.charge_at_station(
        drone,
        service_station,
        THROTTLE,
        1.0,
        POLL_INTERVAL
    ):
        print("INITIAL CHARGE FAILED")
        return

    loaded_item = get_loaded_item(drone, drill_targets)

    if loaded_item is not None:

        if not deliver_at_station(
            drone,
            station,
            outpost_id,
            drill_targets,
            loaded_item
        ):
            print("INITIAL DELIVERY FAILED")
            return

    else:

        if not service.undock(drone, POLL_INTERVAL):
            print("INITIAL UNDOCK FAILED")
            return

    while True:

        item_id, drill_id, stock_count = select_target(
            drills,
            outpost_id,
            drill_targets
        )

        if item_id is None:

            if not wait_for_any_ore_capacity(
                drone,
                outpost_id,
                drill_targets
            ):
                return

            continue

        battery_before = drone.battery.level()

        if not navigation.travel_to_drill(
            drone,
            drill_id,
            THROTTLE,
            POLL_INTERVAL
        ):
            print("DRILL TRAVEL FAILED:", drone.status())
            return

        moved = load_material(
            drone,
            drills[item_id],
            item_id
        )

        if moved <= 0 and cargo.count(drone, item_id) <= 0:

            print("DRILL EMPTY:", drill_id)

            if not service.charge_at_station(
                drone,
                service_station,
                THROTTLE,
                1.0,
                POLL_INTERVAL
            ):
                print("EMPTY DRILL CHARGE FAILED")
                return

            if not service.undock(drone, POLL_INTERVAL):
                print("EMPTY DRILL UNDOCK FAILED")
                return

            sleep(POLL_INTERVAL)
            continue

        if not service.charge_at_station(
            drone,
            service_station,
            THROTTLE,
            1.0,
            POLL_INTERVAL
        ):
            print("CHARGE FAILED")
            return

        battery_after = drone.battery.level()

        print("COLLECTED:", item_id, moved)
        print("BATTERY CONSUMED:", battery_before - battery_after)

        if not deliver_at_station(
            drone,
            station,
            outpost_id,
            drill_targets,
            item_id
        ):
            print("DELIVERY FAILED:", item_id)
            return

        drone.set_status("Collection and delivery completed")