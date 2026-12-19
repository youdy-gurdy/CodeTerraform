# ============================================================
# SAMPLE COURIER v1.2
#
# DESIGN:
# - Monitor required sample stock at outpost_11.
# - Select the lowest-stock sample below the threshold.
# - Detect the source Depot from its biome Outpost.
# - Request 200 units from the corresponding source Depot.
# - Ignore unrelated responses on the shared Drone channel.
# - Wait for the supplied sample to appear in Depot output.
# - Retry loading until the requested quantity is loaded.
# - Deliver the sample to the destination Depot.
# - Wait for automatic Depot-to-Warehouse delivery.
# - Recharge and repeat continuously.
# ============================================================

from storage.core.query import (
    get_outposts_snapshot,
    get_outpost_counts,
)

from transport.drone import (
    cargo,
    navigation,
    service,
    client,
)

from transport.drone.depot.communication import (
    send_supply_request,
    receive_response,
    validate_response,
)

from transport.drone.status import is_stalled


# ============================================================
# CONFIGURATION
# ============================================================

DESTINATION_OUTPOST_ID = "outpost_11"

STOCK_THRESHOLD = 1800
REPLENISH_QUANTITY = 200

THROTTLE = 1.0
POLL_INTERVAL = 5
CHARGE_TARGET = 1.0

DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
)


# ============================================================
# SAMPLE SOURCE MAPPING
# ============================================================

SOURCE_SAMPLES = {
    # Frozen
    "outpost_15": (
        "ice_algae",
        "snow_moss",
        "frost_lichen",
        "cold_spores",
        "ice_crust",
        "frost_fungus",
    ),

    # Coastal
    "outpost_12": (
        "sea_algae",
        "tide_moss",
        "shore_lichen",
        "brine_plankton",
        "salt_crust",
        "coral_fungus",
    ),

    # Geothermal
    "outpost_14": (
        "vent_algae",
        "steam_moss",
        "heat_lichen",
        "hot_spores",
        "heat_crust",
        "vent_fungus",
    ),

    # Volcanic
    "outpost_16": (
        "sulfur_moss",
        "cinder_lichen",
        "ash_spores",
        "lava_algae",
        "magma_crust",
        "black_fungus",
    ),

    # Deep
    "outpost_13": (
        "cave_moss",
        "stone_lichen",
        "crystal_spores",
        "deep_algae",
        "stone_mat",
        "cave_fungus",
    ),
}


ALL_SAMPLE_IDS = tuple(
    item_id
    for samples in SOURCE_SAMPLES.values()
    for item_id in samples
)


# ============================================================
# COMPONENT RESOLUTION
# ============================================================

def resolve_drone_station(outpost_id):

    outpost = get_component(outpost_id)

    if outpost is None:
        print("OUTPOST NOT FOUND:", outpost_id)
        return None

    stations = []

    for station_type in DRONE_STATION_TYPES:

        for ref in outpost.buildings(station_type):

            station = get_component(ref.id)

            if station is None:
                continue

            if station.type_id in DRONE_STATION_TYPES:
                stations.append(station)

    if len(stations) != 1:

        print(
            "INVALID DRONE STATION COUNT:",
            outpost_id,
            len(stations)
        )

        return None

    return stations[0]


def resolve_service_station(outpost_id):

    outpost = get_component(outpost_id)

    if outpost is None:
        return None

    refs = outpost.buildings(
        "drone_service_station"
    )

    if len(refs) != 1:

        print(
            "INVALID SERVICE STATION COUNT:",
            outpost_id,
            len(refs)
        )

        return None

    station = get_component(refs[0].id)

    if (
        station is None
        or station.type_id != "drone_service_station"
    ):
        return None

    return station


def resolve_source_stations():

    stations = {}

    for outpost_id in SOURCE_SAMPLES:

        station = resolve_drone_station(
            outpost_id
        )

        if station is None:

            print(
                "SOURCE DEPOT NOT FOUND:",
                outpost_id
            )

            return None

        stations[outpost_id] = station

        print(
            "SOURCE DEPOT DETECTED:",
            outpost_id,
            station.id
        )

    return stations


def get_source_station(item_id, source_stations):

    for outpost_id, samples in SOURCE_SAMPLES.items():

        if item_id in samples:
            return source_stations.get(outpost_id)

    return None


# ============================================================
# DESTINATION INVENTORY
# ============================================================

def get_destination_counts():

    try:

        snapshot = get_outposts_snapshot([
            DESTINATION_OUTPOST_ID
        ])

    except Exception as error:

        print(
            "DESTINATION INVENTORY SCAN ERROR:",
            str(error)
        )

        return None

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
        or DESTINATION_OUTPOST_ID not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "DESTINATION INVENTORY SCAN FAILED:",
            snapshot.get("errors")
            if isinstance(snapshot, dict)
            else "INVALID SNAPSHOT"
        )

        return None

    counts = get_outpost_counts(
        DESTINATION_OUTPOST_ID,
        ALL_SAMPLE_IDS,
        snapshot
    )

    if not isinstance(counts, dict):
        return None

    return counts


# ============================================================
# SAMPLE SELECTION
# ============================================================

def select_sample(counts):

    candidates = []

    for item_id in ALL_SAMPLE_IDS:

        count = counts.get(item_id, 0)

        if (
            not isinstance(count, (int, float))
            or isinstance(count, bool)
            or count < 0
        ):

            print(
                "INVALID SAMPLE COUNT:",
                item_id,
                count
            )

            return None

        if count < STOCK_THRESHOLD:

            candidates.append((
                count,
                item_id
            ))

    if not candidates:
        return None

    candidates.sort(
        key=lambda entry: entry[0]
    )

    return candidates[0]


# ============================================================
# DEPOT SUPPLY
# ============================================================

def request_sample(
    drone,
    depot_id,
    item_id,
    quantity
):

    comms = get_component("comms")

    if comms is None:
        print("SIGNAL BUS NOT FOUND")
        return 0

    request = send_supply_request(
        comms,
        depot_id,
        drone,
        item_id,
        quantity
    )

    if not request.get("success"):

        print(
            "SAMPLE SUPPLY REQUEST FAILED:",
            item_id,
            request.get("status"),
            request.get("message")
        )

        return 0

    print(
        "SAMPLE SUPPLY REQUESTED:",
        item_id,
        quantity
    )

    while True:

        if is_stalled(drone):

            print(
                "SUPPLY WAIT STOPPED:",
                drone.status()
            )

            return 0

        response = receive_response(
            comms,
            drone
        )

        if response is None:
            sleep(POLL_INTERVAL)
            continue

        validated = validate_response(
            response,
            "supply_result",
            drone,
            depot_id
        )

        if not validated.get("success"):

            status = validated.get("status")

            if status == "unexpected_message":

                received = validated.get(
                    "received",
                    {}
                )

                print(
                    "SAMPLE SUPPLY: IGNORING UNRELATED RESPONSE:",
                    received.get("type"),
                    received.get("depot_id")
                )

                continue

            print(
                "INVALID SUPPLY RESPONSE:",
                status
            )

            return 0

        result = validated.get("message", {})
        moved = result.get("moved", 0)

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
        ):

            print(
                "INVALID SUPPLY QUANTITY:",
                moved
            )

            return 0

        print(
            "SAMPLE SUPPLY RESULT:",
            item_id,
            result.get("status"),
            "MOVED:",
            moved
        )

        return moved


# ============================================================
# DEPOT OUTPUT
# ============================================================

def get_station_item_count(station, item_id):

    try:
        stacks = station.output.stacks()

    except Exception as error:

        print(
            "DEPOT OUTPUT READ FAILED:",
            str(error)
        )

        return None

    total = 0

    for stack in stacks:

        stack_item = getattr(
            stack,
            "id",
            None
        )

        if stack_item is None:
            stack_item = getattr(
                stack,
                "item_id",
                None
            )

        if stack_item != item_id:
            continue

        count = getattr(
            stack,
            "count",
            0
        )

        if (
            not isinstance(count, int)
            or isinstance(count, bool)
            or count < 0
        ):
            return None

        total += count

    return total


# ============================================================
# MATERIAL LOADING
# ============================================================

def load_sample(
    drone,
    source_station,
    item_id,
    quantity
):

    if quantity <= 0:
        return 0

    loaded_total = 0

    drone.set_status(
        "Waiting for sample Depot output: " + item_id
    )

    while loaded_total < quantity:

        if is_stalled(drone):

            print(
                "SAMPLE LOADING STOPPED:",
                item_id,
                drone.status()
            )

            return loaded_total

        station_count = get_station_item_count(
            source_station,
            item_id
        )

        if station_count is None:

            sleep(POLL_INTERVAL)
            continue

        remaining = quantity - loaded_total

        available_space = cargo.space_for(
            drone,
            item_id
        )

        if available_space <= 0:

            print(
                "SAMPLE CARGO SPACE UNAVAILABLE:",
                item_id,
                available_space
            )

            sleep(POLL_INTERVAL)
            continue

        load_amount = min(
            remaining,
            station_count,
            available_space
        )

        if load_amount <= 0:

            sleep(POLL_INTERVAL)
            continue

        drone.set_status(
            "Loading sample: " + item_id
        )

        moved = cargo.load(
            drone,
            item_id,
            load_amount
        )

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
        ):

            print(
                "INVALID SAMPLE LOAD RESULT:",
                item_id,
                moved
            )

            sleep(POLL_INTERVAL)
            continue

        if moved > 0:

            loaded_total += moved

            print(
                "SAMPLE LOAD PROGRESS:",
                item_id,
                loaded_total,
                "/",
                quantity
            )

        else:

            sleep(POLL_INTERVAL)

    print(
        "SAMPLE LOADED:",
        item_id,
        loaded_total
    )

    return loaded_total


# ============================================================
# MATERIAL UNLOADING
# ============================================================

def unload_sample(drone, item_id):

    while True:

        remaining = cargo.count(
            drone,
            item_id
        )

        if remaining <= 0:
            return True

        moved = cargo.unload(
            drone,
            item_id,
            remaining
        )

        after = cargo.count(
            drone,
            item_id
        )

        if after <= 0:
            return True

        if moved <= 0 or after >= remaining:

            print(
                "SAMPLE UNLOAD MADE NO PROGRESS:",
                item_id,
                "REMAINING:",
                after
            )

            return False


# ============================================================
# DEPOT DELIVERY
# ============================================================

def deliver_sample(
    drone,
    destination_station,
    item_id
):

    if cargo.count(drone, item_id) <= 0:
        return True

    if not navigation.travel_to_station(
        drone,
        destination_station.id,
        THROTTLE,
        POLL_INTERVAL
    ):

        print(
            "DESTINATION STATION TRAVEL FAILED:",
            drone.status()
        )

        return False

    drone.set_status(
        "Waiting for sample Depot unload permission"
    )

    result = client.unload_with_permission(
        drone,
        destination_station.id,
        lambda: unload_sample(
            drone,
            item_id
        ),
        POLL_INTERVAL
    )

    if not result:

        print(
            "SAMPLE DELIVERY FAILED:",
            item_id
        )

        return False

    print(
        "SAMPLE UNLOADED:",
        item_id
    )

    return True


# ============================================================
# DEPOT AUTOMATIC DELIVERY
# ============================================================

def wait_for_warehouse_delivery(
    drone,
    destination_station,
    item_id
):

    drone.set_status(
        "Waiting for Warehouse delivery: " + item_id
    )

    while True:

        station_count = get_station_item_count(
            destination_station,
            item_id
        )

        if station_count is None:
            sleep(POLL_INTERVAL)
            continue

        if station_count <= 0:

            print(
                "WAREHOUSE DELIVERY COMPLETED:",
                item_id
            )

            return True

        sleep(POLL_INTERVAL)


# ============================================================
# MAIN
# ============================================================

def run(drone):

    print("=== SAMPLE COURIER v1.2 ===")
    print("DESTINATION:", DESTINATION_OUTPOST_ID)
    print("THRESHOLD:", STOCK_THRESHOLD)
    print("REPLENISH QUANTITY:", REPLENISH_QUANTITY)
    print("REQUIRED SAMPLES:", len(ALL_SAMPLE_IDS))

    destination_station = resolve_drone_station(
        DESTINATION_OUTPOST_ID
    )

    service_station = resolve_service_station(
        DESTINATION_OUTPOST_ID
    )

    source_stations = resolve_source_stations()

    if (
        destination_station is None
        or service_station is None
        or source_stations is None
    ):

        print("COMPONENT RESOLUTION FAILED")
        return

    print(
        "DESTINATION STATION:",
        destination_station.id
    )

    print(
        "SERVICE STATION:",
        service_station.id
    )

    # Deliver any cargo already aboard.
    existing_items = cargo.items(drone)

    if existing_items:

        if len(existing_items) != 1:

            print(
                "UNEXPECTED EXISTING CARGO:",
                existing_items
            )

            return

        item_id = existing_items[0]

        if not deliver_sample(
            drone,
            destination_station,
            item_id
        ):
            return

        if not wait_for_warehouse_delivery(
            drone,
            destination_station,
            item_id
        ):
            return

    # Initial charging.
    if not service.charge_at_station(
        drone,
        service_station,
        THROTTLE,
        CHARGE_TARGET,
        POLL_INTERVAL
    ):

        print("INITIAL CHARGE FAILED")
        return

    while True:

        # ----------------------------------
        # Monitor destination stock.
        # ----------------------------------

        counts = get_destination_counts()

        if counts is None:

            sleep(POLL_INTERVAL)
            continue

        selected = select_sample(counts)

        if selected is None:

            drone.set_status(
                "Monitoring required sample stock"
            )

            sleep(POLL_INTERVAL)
            continue

        current_stock, item_id = selected

        print(
            "LOWEST SAMPLE STOCK:",
            item_id,
            current_stock
        )

        source_station = get_source_station(
            item_id,
            source_stations
        )

        if source_station is None:

            print(
                "SOURCE STATION NOT FOUND FOR SAMPLE:",
                item_id
            )

            return

        # ----------------------------------
        # Check cargo capacity.
        # ----------------------------------

        available_space = cargo.space_for(
            drone,
            item_id
        )

        if available_space < REPLENISH_QUANTITY:

            print(
                "INSUFFICIENT CARGO CAPACITY:",
                item_id,
                available_space
            )

            return

        # ----------------------------------
        # Charge before departure.
        # ----------------------------------

        if not service.charge_at_station(
            drone,
            service_station,
            THROTTLE,
            CHARGE_TARGET,
            POLL_INTERVAL
        ):

            print("PRE-DEPARTURE CHARGE FAILED")
            return

        # ----------------------------------
        # Travel to source Depot.
        # ----------------------------------

        drone.set_status(
            "Traveling to sample source: " + item_id
        )

        if not navigation.travel_to_station(
            drone,
            source_station.id,
            THROTTLE,
            POLL_INTERVAL
        ):

            print(
                "SOURCE STATION TRAVEL FAILED:",
                source_station.id,
                drone.status()
            )

            return

        print(
            "SOURCE STATION ARRIVED:",
            source_station.id
        )

        # ----------------------------------
        # Recheck destination stock.
        # ----------------------------------

        counts = get_destination_counts()

        if counts is None:

            print("DESTINATION STOCK RECHECK FAILED")
            return

        current_stock = counts.get(item_id, 0)

        if current_stock >= STOCK_THRESHOLD:

            print(
                "SAMPLE NO LONGER BELOW THRESHOLD:",
                item_id,
                current_stock
            )

            if not navigation.travel_to_station(
                drone,
                destination_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):

                print("RETURN TO DESTINATION FAILED")
                return

            continue

        # ----------------------------------
        # Request 200 units from source.
        # ----------------------------------

        supplied = request_sample(
            drone,
            source_station.id,
            item_id,
            REPLENISH_QUANTITY
        )

        if supplied <= 0:

            print(
                "NO SAMPLE SUPPLIED:",
                item_id
            )

            if not navigation.travel_to_station(
                drone,
                destination_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):

                print("RETURN TO DESTINATION FAILED")
                return

            continue

        # ----------------------------------
        # Wait for Depot output and load.
        # ----------------------------------

        loaded = load_sample(
            drone,
            source_station,
            item_id,
            supplied
        )

        if loaded <= 0:

            print(
                "SAMPLE LOADING FAILED:",
                item_id
            )

            return

        if loaded != supplied:

            print(
                "PARTIAL SAMPLE LOAD:",
                item_id,
                loaded,
                "EXPECTED:",
                supplied
            )

            return

        # ----------------------------------
        # Deliver to destination Depot.
        # ----------------------------------

        if not deliver_sample(
            drone,
            destination_station,
            item_id
        ):

            print(
                "SAMPLE DELIVERY FAILED:",
                item_id
            )

            return

        # ----------------------------------
        # Wait for Depot automatic delivery.
        # ----------------------------------

        if not wait_for_warehouse_delivery(
            drone,
            destination_station,
            item_id
        ):
            return

        # ----------------------------------
        # Recharge before next cycle.
        # ----------------------------------

        if not service.charge_at_station(
            drone,
            service_station,
            THROTTLE,
            CHARGE_TARGET,
            POLL_INTERVAL
        ):

            print("POST-DELIVERY CHARGE FAILED")
            return

        print(
            "SAMPLE COURIER CYCLE COMPLETED:",
            item_id,
            loaded
        )


run(self)
