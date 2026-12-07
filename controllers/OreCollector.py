# ==========================================
# ORE COLLECTOR v1.0
# Automated collecting, delivery and charging
# ==========================================

DRILL_ID = "mining_drill_1"
OUTPOST_ID = "outpost_7"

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


def resolve_components():

    global STATION_ID
    global SERVICE_STATION_ID
    global ITEM_ID

    drill = get_component(DRILL_ID)

    if drill is None or drill.type_id != "mining_drill":
        print("INVALID DRILL:", DRILL_ID)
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

    if drone.current_station() == STATION_ID:
        drone.undock()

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


def return_to_station(drone):

    if drone.current_station() == STATION_ID:
        return True

    action = drone.go_to_station(STATION_ID)

    if action.status != "ok":
        print("RETURN FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_station(drone)


def go_to_service_station(drone):

    if drone.current_station() == SERVICE_STATION_ID:
        return True

    action = drone.go_to_station(SERVICE_STATION_ID)

    if action.status != "ok":
        print("SERVICE STATION TRAVEL FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_service_station(drone)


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


def deliver_at_station(drone):

    if not return_to_station(drone):
        return False

    drone.set_status("Unloading material")

    if not unload_material(drone):
        return False

    return True


def charge_at_service_station(drone, service_station):

    if not go_to_service_station(drone):
        return False

    print("WAITING FOR CHARGE:", drone.id)

    while True:

        if drone.id not in service_station.get_docked():
            sleep(POLL_INTERVAL)
            continue

        charge_info = service_station.status(drone.id)

        if not isinstance(charge_info, dict):
            print("INVALID CHARGE STATUS")
            return False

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


def run():

    drone = self

    print("DRONE COLLECTOR START")

    drill, station, service_station = resolve_components()

    if drill is None:
        print("COMPONENT RESOLUTION FAILED")
        return

    print("MINING ITEM:", ITEM_ID)

    if not deliver_at_station(drone):
        print("INITIAL DELIVERY FAILED")
        return

    if not charge_at_service_station(drone, service_station):
        print("INITIAL CHARGE FAILED")
        return

    while True:

        battery_before = drone.battery.level()

        if not go_to_drill(drone):
            return

        moved = load_material(drone, drill)

        if moved <= 0 and get_material_count(drone) <= 0:
            sleep(POLL_INTERVAL)
            continue

        if not deliver_at_station(drone):
            print("DELIVERY FAILED")
            return

        battery_after = drone.battery.level()

        print("COLLECTED:", moved)
        print("BATTERY CONSUMED:", battery_before - battery_after)

        if not charge_at_service_station(drone, service_station):
            print("CHARGE FAILED")
            return

        drone.set_status("Collection and charging completed")


run()
