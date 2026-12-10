# ==========================================
# ORE COLLECTOR v1.3
# Automated collecting, charging and
# capacity-gated delivery
# ==========================================

from storage.core.destinations import get_destination


DRILL_ID = "mining_drill_ind_1"
OUTPOST_ID = "outpost_8"

THROTTLE = 1
POLL_INTERVAL = 5


def is_drone_stalled(drone):

    return drone.status() in (
        "scrambled",
        "stalled_no_battery",
        "stalled_no_oil",
        "stalled_no_route",
        "being_rescued"
    )


def get_material_count(drone):

    return drone.cargo.contents().get(ITEM_ID, 0)


def get_stack_value(stack, key, default=None):

    try:
        return getattr(stack, key)
    except Exception:
        return default


def get_station_material_count(station):

    try:
        stacks = station.output.stacks()

    except Exception:
        return None

    total = 0

    for stack in stacks:

        item_id = get_stack_value(stack, "id")
        count = get_stack_value(stack, "count", 0)

        if item_id != ITEM_ID:
            continue

        if not isinstance(count, int) or count < 0:
            return None

        total += count

    return total


def resolve_components():

    global STATION_ID
    global SERVICE_STATION_ID
    global ITEM_ID

    drill = get_component(DRILL_ID)

    if drill is None:
        print("DRILL NOT FOUND:", DRILL_ID)
        return None, None, None

    site = drill.site()

    if site is None:
        print("DRILL HAS NO MINING SITE")
        return None, None, None

    ITEM_ID = site.item_id

    if not ITEM_ID:
        print("MINING ITEM NOT FOUND")
        return None, None, None

    outpost = get_component(OUTPOST_ID)

    if outpost is None:
        print("OUTPOST NOT FOUND:", OUTPOST_ID)
        return None, None, None

    station_refs = outpost.buildings("drone_station")

    if len(station_refs) != 1:
        print("INVALID DRONE STATION COUNT:", len(station_refs))
        return None, None, None

    station = get_component(station_refs[0].id)

    if station is None or station.type_id != "drone_station":
        print("DRONE STATION NOT FOUND")
        return None, None, None

    STATION_ID = station.id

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

    return drill, station, service_station


def wait_for_drill(drone):

    while drone.current_drill() != DRILL_ID:

        if is_drone_stalled(drone):
            print("DRILL TRAVEL STOPPED:", drone.status())
            return False

        sleep(POLL_INTERVAL)

    return True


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


def go_to_drill(drone):

    if drone.current_drill() == DRILL_ID:
        return True

    if drone.current_station():

        result = drone.undock()

        if result.status != "ok":
            print("UNDOCK FAILED:", result.status)
            return False

    action = drone.go_to_drill(DRILL_ID)

    if action.status != "ok":
        print("DRILL TRAVEL FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_drill(drone)


def load_material(drone, drill):

    output_count = drill.output.count()

    if output_count <= 0:
        return 0

    cargo_space = drone.cargo.space_for(ITEM_ID)
    load_count = min(output_count, cargo_space)

    if load_count <= 0:
        return 0

    result = drone.cargo.load(ITEM_ID, load_count)

    return result.moved


def go_to_service_station(drone):

    if drone.current_station() == SERVICE_STATION_ID:
        return True

    action = drone.go_to_station(SERVICE_STATION_ID)

    if action.status != "ok":
        print("SERVICE STATION TRAVEL FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_service_station(drone)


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


def has_warehouse_capacity(drone, station):

    cargo_count = get_material_count(drone)

    if cargo_count <= 0:
        return True

    station_count = get_station_material_count(station)

    if station_count is None:
        return False

    required_count = cargo_count + station_count

    try:

        result = get_destination(
            OUTPOST_ID,
            ITEM_ID,
            required_count,
            None,
            ("warehouse",)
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


def wait_for_warehouse_capacity(drone, station):

    while True:

        if is_drone_stalled(drone):
            print("CAPACITY WAIT STOPPED:", drone.status())
            return False

        if has_warehouse_capacity(drone, station):
            print("WAREHOUSE CAPACITY AVAILABLE")
            return True

        drone.set_status("Waiting for warehouse capacity")

        sleep(POLL_INTERVAL)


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


def unload_material(drone):

    while True:

        remaining = get_material_count(drone)

        if remaining <= 0:
            return True

        result = drone.cargo.unload(ITEM_ID, remaining)

        remaining_after = get_material_count(drone)

        if remaining_after <= 0:
            return True

        if remaining_after == remaining:
            print("UNLOAD WAITING FOR CAPACITY")

        sleep(POLL_INTERVAL)


def deliver_at_station(drone, station):

    if get_material_count(drone) <= 0:
        return True

    if not undock_after_charge(drone):
        return False

    if not wait_for_warehouse_capacity(drone, station):
        return False

    if not dock_at_station(drone):
        return False

    drone.set_status("Unloading material")

    if not unload_material(drone):
        return False

    print("DELIVERY COMPLETED")

    return True


def process_empty_drill(drone, service_station):

    if not charge_at_service_station(drone, service_station):
        return False

    if not undock_after_charge(drone):
        return False

    return True


def run():

    drone = self

    print("DRONE COLLECTOR START")

    drill, station, service_station = resolve_components()

    if drill is None:
        print("COMPONENT RESOLUTION FAILED")
        return

    print("MINING ITEM:", ITEM_ID)

    # Charge before starting collection or delivery.
    if not charge_at_service_station(drone, service_station):
        print("INITIAL CHARGE FAILED")
        return

    # Preserve and deliver cargo already onboard.
    if get_material_count(drone) > 0:

        if not deliver_at_station(drone, station):
            print("INITIAL DELIVERY FAILED")
            return

    else:

        if not undock_after_charge(drone):
            print("INITIAL UNDOCK FAILED")
            return

    while True:

        battery_before = drone.battery.level()

        if not go_to_drill(drone):
            return

        moved = load_material(drone, drill)

        if moved <= 0 and get_material_count(drone) <= 0:

            if not process_empty_drill(drone, service_station):
                print("EMPTY DRILL CHARGE FAILED")
                return

            sleep(POLL_INTERVAL)
            continue

        # Keep cargo onboard while charging.
        if not charge_at_service_station(drone, service_station):
            print("CHARGE FAILED")
            return

        battery_after = drone.battery.level()

        print("COLLECTED:", moved)
        print("BATTERY CONSUMED:", battery_before - battery_after)

        # Undock and wait in place until storage capacity is available.
        if not deliver_at_station(drone, station):
            print("DELIVERY FAILED")
            return

        drone.set_status("Collection and delivery completed")


run()