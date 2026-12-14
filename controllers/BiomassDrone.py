# ==========================================
# BIOMASS DRONE v1.0
# Sequential sample transportation
# ==========================================

from storage.core.query import (
    get_outpost_inventory_snapshot,
    get_outpost_counts,
)


DESTINATION_OUTPOST = "outpost_11"
SERVICE_STATION_ID = "drone_service_13"

THROTTLE = 1
POLL_INTERVAL = 5
SAMPLE_TARGET = 406


ROUTE = (
    (
        "outpost_15",
        "drone_station_lrg_13",
        (
            "ice_algae",
            "snow_moss",
            "frost_lichen",
            "cold_spores",
            "ice_crust",
            "frost_fungus",
        ),
    ),
    (
        "outpost_12",
        "drone_station_lrg_10",
        (
            "sea_algae",
            "tide_moss",
            "shore_lichen",
            "brine_plankton",
            "salt_crust",
            "coral_fungus",
        ),
    ),
    (
        "outpost_14",
        "drone_station_lrg_12",
        (
            "vent_algae",
            "steam_moss",
            "heat_lichen",
            "hot_spores",
            "heat_crust",
            "vent_fungus",
        ),
    ),
    (
        "outpost_16",
        "drone_station_lrg_14",
        (
            "sulfur_moss",
            "cinder_lichen",
            "ash_spores",
            "lava_algae",
            "magma_crust",
            "black_fungus",
        ),
    ),
    (
        "outpost_13",
        "drone_station_lrg_11",
        (
            "cave_moss",
            "stone_lichen",
            "crystal_spores",
            "deep_algae",
            "stone_mat",
            "cave_fungus",
        ),
    ),
)


ALL_SAMPLE_IDS = (
    "ice_algae",
    "snow_moss",
    "frost_lichen",
    "cold_spores",
    "ice_crust",
    "frost_fungus",
    "sea_algae",
    "tide_moss",
    "shore_lichen",
    "brine_plankton",
    "salt_crust",
    "coral_fungus",
    "vent_algae",
    "steam_moss",
    "heat_lichen",
    "hot_spores",
    "heat_crust",
    "vent_fungus",
    "sulfur_moss",
    "cinder_lichen",
    "ash_spores",
    "lava_algae",
    "magma_crust",
    "black_fungus",
    "cave_moss",
    "stone_lichen",
    "crystal_spores",
    "deep_algae",
    "stone_mat",
    "cave_fungus",
)


DESTINATION_STATION_TYPE = "drone_station_large"


def is_drone_stalled(drone):

    return drone.status() in (
        "scrambled",
        "stalled_no_battery",
        "stalled_no_oil",
        "stalled_no_route",
        "being_rescued",
    )


def get_cargo_contents(drone):

    try:
        contents = drone.cargo.contents()
    except Exception:
        return None

    if not isinstance(contents, dict):
        return None

    return contents


def get_stack_value(stack, key, default=None):

    try:
        return getattr(stack, key)
    except Exception:
        return default


def get_station_stock(station, item_id):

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


def get_destination_counts():

    snapshot = get_outpost_inventory_snapshot(
        DESTINATION_OUTPOST
    )

    if (
        not snapshot.get("success", False)
        or snapshot.get("errors")
    ):
        print(
            "DESTINATION INVENTORY SCAN FAILED:",
            snapshot.get("errors")
        )
        return None

    counts = get_outpost_counts(
        DESTINATION_OUTPOST,
        ALL_SAMPLE_IDS,
        snapshot
    )

    if not isinstance(counts, dict):
        return None

    return counts


def get_next_target(counts):

    for outpost_id, station_id, samples in ROUTE:

        for item_id in samples:

            delivered = counts.get(item_id, 0)

            if (
                not isinstance(delivered, (int, float))
                or delivered < 0
            ):
                return None

            if delivered < SAMPLE_TARGET:

                return (
                    outpost_id,
                    station_id,
                    item_id,
                    delivered,
                )

    return None


def resolve_destination_station():

    outpost = get_component(DESTINATION_OUTPOST)

    if outpost is None:
        print("DESTINATION OUTPOST NOT FOUND")
        return None

    stations = []

    for ref in outpost.buildings():

        component = get_component(ref.id)

        if (
            component is not None
            and component.type_id == DESTINATION_STATION_TYPE
        ):
            stations.append(component)

    if len(stations) != 1:

        print(
            "INVALID DESTINATION STATION COUNT:",
            len(stations)
        )

        return None

    return stations[0]


def resolve_service_station():

    station = get_component(SERVICE_STATION_ID)

    if station is None:
        print("SERVICE STATION NOT FOUND:", SERVICE_STATION_ID)
        return None

    if station.type_id != "drone_service_station":
        print("INVALID SERVICE STATION TYPE:", station.type_id)
        return None

    return station


def wait_for_station(drone, station_id):

    while drone.current_station() != station_id:

        if is_drone_stalled(drone):
            print(
                "TRAVEL STOPPED:",
                drone.status()
            )
            return False

        sleep(POLL_INTERVAL)

    return True


def travel_to_station(drone, station_id):

    if drone.current_station() == station_id:
        return True

    if drone.current_station():

        result = drone.undock()

        if result.status != "ok":
            print("UNDOCK FAILED:", result.status)
            return False

    action = drone.go_to_station(station_id)

    if action.status != "ok":
        print("TRAVEL REQUEST FAILED:", action.status)
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_station(
        drone,
        station_id
    )


def charge_at_service_station(drone, service_station):

    if not travel_to_station(
        drone,
        service_station.id
    ):
        return False

    print("WAITING FOR FULL CHARGE:", drone.id)

    while True:

        if is_drone_stalled(drone):
            print("CHARGING STOPPED:", drone.status())
            return False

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
            print("CHARGE COMPLETED:", battery_wh, "/", capacity_wh)
            return True

        sleep(POLL_INTERVAL)


def load_from_depot(drone, station, item_id):

    stock = get_station_stock(station, item_id)

    if stock is None or stock <= 0:
        return 0

    cargo = get_cargo_contents(drone)

    if cargo is None:
        return 0

    space = drone.cargo.space_for(item_id)

    load_quantity = min(
        stock,
        space
    )

    if load_quantity <= 0:
        return 0

    print(
        "LOADING:",
        item_id,
        "QUANTITY:",
        load_quantity
    )

    result = drone.cargo.load(
        item_id,
        load_quantity
    )

    if result.status != "ok":
        print("LOAD FAILED:", result.status)
        return 0

    moved = result.moved or 0

    print(
        "LOAD COMPLETED:",
        item_id,
        "MOVED:",
        moved
    )

    return moved


def unload_cargo(drone):

    cargo = get_cargo_contents(drone)

    if cargo is None:
        return False

    for item_id, count in cargo.items():

        if count <= 0:
            continue

        print(
            "UNLOADING:",
            item_id,
            "QUANTITY:",
            count
        )

        drone.cargo.unload(
            item_id,
            count
        )

    remaining = get_cargo_contents(drone)

    if remaining is None:
        return False

    for count in remaining.values():

        if count > 0:
            return False

    return True


def wait_for_delivery(
    drone,
    destination_station,
    expected_counts
):

    print("WAITING FOR STORAGE DELIVERY")

    while True:

        if is_drone_stalled(drone):
            print("DELIVERY WAIT STOPPED:", drone.status())
            return False

        counts = get_destination_counts()

        if counts is None:
            sleep(POLL_INTERVAL)
            continue

        completed = True

        for item_id, required_count in expected_counts.items():

            if counts.get(item_id, 0) < required_count:
                completed = False
                break

        if completed:

            try:
                output = destination_station.output.stacks()
            except Exception:
                output = None

            if output is not None:

                output_count = 0

                for stack in output:

                    count = get_stack_value(
                        stack,
                        "count",
                        0
                    )

                    if isinstance(count, int) and count > 0:
                        output_count += count

                if output_count == 0:
                    print("STORAGE DELIVERY COMPLETED")
                    return True

        sleep(POLL_INTERVAL)


def deliver_existing_cargo(
    drone,
    destination_station,
    service_station
):

    cargo = get_cargo_contents(drone)

    if cargo is None:
        return False

    counts = get_destination_counts()

    if counts is None:
        return False

    expected_counts = {}

    for item_id, count in cargo.items():

        if count <= 0:
            continue

        expected_counts[item_id] = (
            counts.get(item_id, 0) + count
        )

    if not expected_counts:
        return charge_at_service_station(
            drone,
            service_station
        )

    if not travel_to_station(
        drone,
        destination_station.id
    ):
        return False

    if not unload_cargo(drone):
        print("CARGO UNLOAD INCOMPLETE")
        return False

    if not wait_for_delivery(
        drone,
        destination_station,
        expected_counts
    ):
        return False

    return charge_at_service_station(
        drone,
        service_station
    )


def process_target(
    drone,
    destination_station,
    service_station,
    outpost_id,
    station_id,
    item_id
):

    source_station = get_component(station_id)

    if source_station is None:
        print("SOURCE STATION NOT FOUND:", station_id)
        return False

    if not travel_to_station(
        drone,
        station_id
    ):
        return False

    moved = 0

    while moved <= 0:

        if is_drone_stalled(drone):
            return False

        moved = load_from_depot(
            drone,
            source_station,
            item_id
        )

        if moved <= 0:
            sleep(POLL_INTERVAL)

    if not travel_to_station(
        drone,
        destination_station.id
    ):
        return False

    counts = get_destination_counts()

    if counts is None:
        return False

    expected_count = counts.get(item_id, 0) + moved

    if not unload_cargo(drone):
        print("DELIVERY UNLOAD FAILED:", item_id)
        return False

    if not wait_for_delivery(
        drone,
        destination_station,
        {
            item_id: expected_count
        }
    ):
        return False

    # Every delivery must be followed by a full charge.
    return charge_at_service_station(
        drone,
        service_station
    )


def run():

    drone = self

    print("BIOMASS DRONE START:", drone.id)

    destination_station = resolve_destination_station()

    if destination_station is None:
        print("DESTINATION STATION RESOLUTION FAILED")
        return

    service_station = resolve_service_station()

    if service_station is None:
        print("SERVICE STATION RESOLUTION FAILED")
        return

    # Deliver cargo left onboard after restart first.
    cargo = get_cargo_contents(drone)

    if cargo is None:
        print("CARGO READ FAILED")
        return

    if any(count > 0 for count in cargo.values()):

        print("EXISTING CARGO DETECTED")

        if not deliver_existing_cargo(
            drone,
            destination_station,
            service_station
        ):
            print("EXISTING CARGO DELIVERY FAILED")
            return

    else:
        # Also ensure a full battery before the first departure.
        if not charge_at_service_station(
            drone,
            service_station
        ):
            print("INITIAL CHARGE FAILED")
            return

    while True:

        counts = get_destination_counts()

        if counts is None:
            sleep(POLL_INTERVAL)
            continue

        target = get_next_target(counts)

        if target is None:
            print("BIOMASS TRANSPORT COMPLETED")
            return

        (
            outpost_id,
            station_id,
            item_id,
            delivered,
        ) = target

        print(
            "NEXT SAMPLE:",
            item_id,
            "DELIVERED:",
            delivered,
            "SOURCE:",
            outpost_id
        )

        if not process_target(
            drone,
            destination_station,
            service_station,
            outpost_id,
            station_id,
            item_id
        ):

            print(
                "SAMPLE TRANSPORT FAILED:",
                item_id
            )
            return


run()
