# ==========================================
# ORE COLLECTOR v1.1
# Multi-drill ore collection with
# lowest-inventory-first priority
# Requires 200 units of warehouse capacity
#
# DESIGN:
# - Automatically detect standard or large drone station.
# - Reuse inventory snapshots during capacity checks.
# - Use one inventory scan per target-selection cycle.
# ==========================================

from storage.core.destinations import get_destination
from storage.core.query import (
    get_outposts_snapshot,
    get_outpost_counts,
)


OUTPOST_ID = "outpost_8"

DRILL_TARGETS = (
    ("iron_ore", "mining_drill_1"),
    ("silicon", "mining_drill_3"),
    ("titanium", "mining_drill_ind_2"),
    # ("cobalt", "mining_drill_heavy_3"),
    # ("rare_earth", "mining_drill_heavy_5"),
    # ("neutronium", "mining_drill_heavy_6"),
)

DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
)

MAX_LOAD = 200
THROTTLE = 1
POLL_INTERVAL = 5


# ==========================================
# DRONE STATUS
# ==========================================

def is_drone_stalled(drone):

    return drone.status() in (
        "scrambled",
        "stalled_no_battery",
        "stalled_no_oil",
        "stalled_no_route",
        "being_rescued"
    )


def get_material_count(drone, item_id):

    return drone.cargo.contents().get(item_id, 0)


# ==========================================
# INVENTORY SNAPSHOT
# ==========================================

def get_inventory_snapshot():

    try:
        snapshot = get_outposts_snapshot([OUTPOST_ID])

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

def resolve_components():

    global STATION_ID
    global SERVICE_STATION_ID

    outpost = get_component(OUTPOST_ID)

    if outpost is None:
        print("OUTPOST NOT FOUND:", OUTPOST_ID)
        return None, None, None

    drills = {}

    for item_id, drill_id in DRILL_TARGETS:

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

        refs = outpost.buildings(station_type)

        for ref in refs:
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

    STATION_ID = station.id

    print("DRONE STATION:", STATION_ID)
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

    SERVICE_STATION_ID = service_station.id

    return drills, station, service_station


# ==========================================
# WAREHOUSE CAPACITY
# ==========================================

def has_ore_capacity(item_id, snapshot):

    if snapshot is None:
        return False

    try:

        result = get_destination(
            OUTPOST_ID,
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


def has_any_ore_capacity(snapshot):

    if snapshot is None:
        return False

    for item_id, drill_id in DRILL_TARGETS:

        if has_ore_capacity(item_id, snapshot):
            print("WAREHOUSE CAPACITY AVAILABLE:", item_id)
            return True

    return False


def wait_for_any_ore_capacity(drone):

    print("WAITING FOR 200 ORE CAPACITY")

    drone.set_status("Waiting for 200 ore warehouse capacity")

    while True:

        if is_drone_stalled(drone):
            print("CAPACITY WAIT STOPPED:", drone.status())
            return False

        snapshot = get_inventory_snapshot()

        if has_any_ore_capacity(snapshot):
            print("WAREHOUSE CAPACITY READY")
            return True

        sleep(POLL_INTERVAL)


def has_warehouse_capacity(
    drone,
    station,
    item_id,
    snapshot
):

    if snapshot is None:
        return False

    cargo_count = get_material_count(drone, item_id)

    if cargo_count <= 0:
        return True

    station_count = get_station_material_count(station, item_id)

    if station_count is None:
        return False

    required_count = cargo_count + station_count

    try:

        result = get_destination(
            OUTPOST_ID,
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


def wait_for_warehouse_capacity(drone, station, item_id):

    while True:

        if is_drone_stalled(drone):
            print("CAPACITY WAIT STOPPED:", drone.status())
            return False

        snapshot = get_inventory_snapshot()

        if has_warehouse_capacity(
            drone,
            station,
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

def select_target(drills):

    item_ids = [
        item_id
        for item_id, drill_id in DRILL_TARGETS
    ]

    snapshot = get_inventory_snapshot()

    if snapshot is None:
        return None, None, None

    counts = get_outpost_counts(
        OUTPOST_ID,
        item_ids,
        snapshot
    )

    if not isinstance(counts, dict):
        print("INVALID INVENTORY COUNTS")
        return None, None, None

    selected_item = None
    selected_drill = None
    selected_count = None

    for item_id, drill_id in DRILL_TARGETS:

        if not has_ore_capacity(item_id, snapshot):
            print("ORE SKIPPED (CAPACITY BELOW 200):", item_id)
            continue

        count = counts.get(item_id, 0)

        if not isinstance(count, (int, float)) or count < 0:
            print("INVALID INVENTORY COUNT:", item_id, count)
            return None, None, None

        print("ORE STOCK:", item_id, count)

        if (
            selected_count is None
            or count < selected_count
        ):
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

    return (
        selected_item,
        selected_drill,
        selected_count
    )


# ==========================================
# DRILL NAVIGATION
# ==========================================

def wait_for_drill(drone, drill_id):

    while drone.current_drill() != drill_id:

        if is_drone_stalled(drone):
            print("DRILL TRAVEL STOPPED:", drone.status())
            return False

        sleep(POLL_INTERVAL)

    return True


def go_to_drill(drone, drill_id):

    if drone.current_drill() == drill_id:
        return True

    if drone.current_station():

        result = drone.undock()

        if result.status != "ok":
            print("UNDOCK FAILED:", result.status)
            return False

    action = drone.go_to_drill(drill_id)

    if action.status != "ok":
        print("DRILL TRAVEL FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_drill(drone, drill_id)


# ==========================================
# MATERIAL LOADING
# ==========================================

def load_material(drone, drill, item_id):

    output_count = drill.output.count()

    if output_count <= 0:
        return 0

    current_count = get_material_count(drone, item_id)
    remaining_limit = MAX_LOAD - current_count

    if remaining_limit <= 0:
        return 0

    cargo_space = drone.cargo.space_for(item_id)

    load_count = min(
        output_count,
        cargo_space,
        remaining_limit
    )

    if load_count <= 0:
        return 0

    result = drone.cargo.load(item_id, load_count)

    return result.moved


# ==========================================
# STATION NAVIGATION
# ==========================================

def wait_for_station(drone):

    while drone.current_station() != STATION_ID:

        if is_drone_stalled(drone):
            print("RETURN STOPPED:", drone.status())
            return False

        sleep(POLL_INTERVAL)

    return True


def wait_for_service_station(drone):

    while drone.current_station() != SERVICE_STATION_ID:

        if is_drone_stalled(drone):
            print("SERVICE STATION TRAVEL STOPPED:", drone.status())
            return False

        sleep(POLL_INTERVAL)

    return True


def go_to_service_station(drone):

    if drone.current_station() == SERVICE_STATION_ID:
        return True

    action = drone.go_to_station(SERVICE_STATION_ID)

    if action.status != "ok":
        print("SERVICE STATION TRAVEL FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_service_station(drone)


def return_to_station(drone):

    if drone.current_station() == STATION_ID:
        return True

    action = drone.go_to_station(STATION_ID)

    if action.status != "ok":
        print("RETURN FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_station(drone)


def dock_at_station(drone):

    if drone.current_station() == STATION_ID:
        return True

    action = drone.go_to_station(STATION_ID)

    if action.status != "ok":
        print("DOCK REQUEST FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_station(drone)


# ==========================================
# CHARGING
# ==========================================

def charge_at_service_station(drone, service_station):

    if not go_to_service_station(drone):
        return False

    print("WAITING FOR CHARGE:", drone.id)

    drone.set_status("Waiting for battery charge")

    while True:

        if drone.id not in service_station.get_docked():
            sleep(POLL_INTERVAL)
            continue

        charge_info = service_station.status(drone.id)

        if not isinstance(charge_info, dict):
            sleep(POLL_INTERVAL)
            continue

        battery_wh = charge_info.get("battery_wh")
        capacity_wh = charge_info.get("capacity_wh")

        if (
            not isinstance(battery_wh, (int, float))
            or not isinstance(capacity_wh, (int, float))
            or capacity_wh <= 0
        ):
            print("INVALID BATTERY STATUS")
            return False

        if battery_wh >= capacity_wh:
            print("CHARGE COMPLETED")
            drone.set_status("Battery fully charged")
            return True

        sleep(POLL_INTERVAL)


def undock_after_charge(drone):

    if drone.current_station() != SERVICE_STATION_ID:
        return True

    result = drone.undock()

    if result.status != "ok":
        print("SERVICE STATION UNDOCK FAILED:", result.status)
        return False

    drone.set_status("Undocked - checking warehouse capacity")

    while drone.current_station() == SERVICE_STATION_ID:

        if is_drone_stalled(drone):
            print("UNDOCK STOPPED:", drone.status())
            return False

        sleep(POLL_INTERVAL)

    return True


def process_empty_drill(drone, service_station):

    if not charge_at_service_station(drone, service_station):
        return False

    if not undock_after_charge(drone):
        return False

    return True


# ==========================================
# CARGO DELIVERY
# ==========================================

def unload_material(drone, item_id):

    while True:

        remaining = get_material_count(drone, item_id)

        if remaining <= 0:
            return True

        drone.cargo.unload(item_id, remaining)

        remaining_after = get_material_count(drone, item_id)

        if remaining_after <= 0:
            return True

        if remaining_after == remaining:
            print("UNLOAD WAITING FOR CAPACITY:", item_id)

        sleep(POLL_INTERVAL)


def deliver_at_station(drone, station, item_id):

    if get_material_count(drone, item_id) <= 0:
        return True

    if not undock_after_charge(drone):
        return False

    if not wait_for_warehouse_capacity(drone, station, item_id):
        return False

    if not dock_at_station(drone):
        return False

    drone.set_status("Unloading " + item_id)

    if not unload_material(drone, item_id):
        return False

    print("DELIVERY COMPLETED:", item_id)

    drone.set_status("Waiting for depot transfer")
    print("WAITING FOR DEPOT TRANSFER: 25 seconds")
    sleep(25)

    if not wait_for_any_ore_capacity(drone):
        return False

    return True


# ==========================================
# CARGO STATE
# ==========================================

def get_loaded_item(drone):

    contents = drone.cargo.contents()

    for item_id, drill_id in DRILL_TARGETS:

        if contents.get(item_id, 0) > 0:
            return item_id

    return None


# ==========================================
# MAIN
# ==========================================

def run():

    drone = self

    print("DRONE COLLECTOR START")
    print("OUTPOST:", OUTPOST_ID)
    print("MAX LOAD:", MAX_LOAD)

    drills, station, service_station = resolve_components()

    if drills is None:
        print("COMPONENT RESOLUTION FAILED")
        return

    if not charge_at_service_station(drone, service_station):
        print("INITIAL CHARGE FAILED")
        return

    loaded_item = get_loaded_item(drone)

    if loaded_item is not None:

        if not deliver_at_station(drone, station, loaded_item):
            print("INITIAL DELIVERY FAILED")
            return

    else:

        if not undock_after_charge(drone):
            print("INITIAL UNDOCK FAILED")
            return

    while True:

        item_id, drill_id, stock_count = select_target(drills)

        if item_id is None:

            if not wait_for_any_ore_capacity(drone):
                return

            continue

        battery_before = drone.battery.level()

        if not go_to_drill(drone, drill_id):
            return

        moved = load_material(
            drone,
            drills[item_id],
            item_id
        )

        if moved <= 0 and get_material_count(drone, item_id) <= 0:

            print("DRILL EMPTY:", drill_id)

            if not process_empty_drill(drone, service_station):
                print("EMPTY DRILL CHARGE FAILED")
                return

            sleep(POLL_INTERVAL)
            continue

        if not charge_at_service_station(drone, service_station):
            print("CHARGE FAILED")
            return

        battery_after = drone.battery.level()

        print("COLLECTED:", item_id, moved)
        print("BATTERY CONSUMED:", battery_before - battery_after)

        if not deliver_at_station(drone, station, item_id):
            print("DELIVERY FAILED:", item_id)
            return

        drone.set_status("Collection and delivery completed")


run()
