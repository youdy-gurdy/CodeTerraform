# ==========================================
# AGRICULTURE SUPPLY COURIER v1.6
#
# DESIGN:
# - Recover existing Drone Cargo at startup.
# - Scan all Storage Manager inventory at Home and Source.
# - Replenish low agriculture supplies.
# - Limit Depot requests to available cargo capacity.
# - Skip a material when its Depot response times out.
# - Return to Home when Cargo cannot accept more material.
# - Let the Depot return remaining station Output to storage.
# - Recharge and repeat continuously.
# ==========================================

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
    get_response_type,
    validate_response,
)

from transport.drone.status import is_stalled


# ==========================================
# CONFIGURATION
# ==========================================

HOME_OUTPOST_ID = "outpost_home"
SOURCE_OUTPOST_ID = "outpost_17"

MATERIALS = (
    "fertilizer",
    "growth_accelerant",
    "yield_amplifier",
)

HOME_STOCK_THRESHOLD = 1800
HOME_STOCK_CAPACITY = 2000

DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
)

THROTTLE = 1
POLL_INTERVAL = 5
REQUEST_TIMEOUT = 60
CHARGE_TARGET = 1.0


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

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


# ==========================================
# INVENTORY
# ==========================================

def get_material_counts(outpost_id):

    try:

        snapshot = get_outposts_snapshot([
            outpost_id
        ])

    except Exception as error:

        print(
            "AGRICULTURE SUPPLY SCAN ERROR:",
            outpost_id,
            str(error)
        )

        return None

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
        or outpost_id not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "AGRICULTURE SUPPLY SCAN FAILED:",
            outpost_id,
            snapshot.get("errors")
            if isinstance(snapshot, dict)
            else "INVALID SNAPSHOT"
        )

        return None

    counts = get_outpost_counts(
        outpost_id,
        MATERIALS,
        snapshot
    )

    if not isinstance(counts, dict):
        print("INVALID AGRICULTURE SUPPLY COUNTS:", outpost_id)
        return None

    for material_id in MATERIALS:

        count = counts.get(material_id)

        if (
            not isinstance(count, int)
            or isinstance(count, bool)
            or count < 0
        ):

            print(
                "INVALID AGRICULTURE SUPPLY COUNT:",
                outpost_id,
                material_id,
                count
            )

            return None

    return counts


def get_home_material_counts():
    return get_material_counts(HOME_OUTPOST_ID)


def get_source_material_counts():
    return get_material_counts(SOURCE_OUTPOST_ID)


# ==========================================
# DEPOT SUPPLY
# ==========================================

def request_material(
    drone,
    depot_id,
    material_id,
    quantity
):

    if quantity <= 0:
        return 0

    comms = get_component("comms")

    if comms is None:
        print("SIGNAL BUS NOT FOUND")
        return 0

    request = send_supply_request(
        comms,
        depot_id,
        drone,
        material_id,
        quantity
    )

    if not request.get("success"):

        print(
            "AGRICULTURE SUPPLY REQUEST FAILED:",
            material_id,
            request.get("status")
        )

        return 0

    waited = 0

    while waited < REQUEST_TIMEOUT:

        if is_stalled(drone):

            print(
                "AGRICULTURE SUPPLY WAIT STOPPED:",
                drone.status()
            )

            return 0

        response = receive_response(
            comms,
            drone
        )

        if response is None:

            sleep(POLL_INTERVAL)
            waited += POLL_INTERVAL
            continue

        if not response.get("success"):

            print(
                "AGRICULTURE SUPPLY RESPONSE ERROR:",
                response.get("status")
            )

            return 0

        if get_response_type(response) != "supply_result":
            sleep(POLL_INTERVAL)
            waited += POLL_INTERVAL
            continue

        validated = validate_response(
            response,
            "supply_result",
            drone,
            depot_id
        )

        if not validated.get("success"):

            if validated.get("status") == "unexpected_message":

                sleep(POLL_INTERVAL)
                waited += POLL_INTERVAL
                continue

            print(
                "INVALID AGRICULTURE SUPPLY RESPONSE:",
                material_id,
                validated.get("status")
            )

            return 0

        result = validated.get("message", {})
        moved = result.get("moved", 0)

        if (
            result.get("item_id") != material_id
            or not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > quantity
        ):

            print(
                "INVALID AGRICULTURE SUPPLY QUANTITY:",
                material_id,
                moved
            )

            return 0

        return moved

    print(
        "AGRICULTURE SUPPLY RESPONSE TIMEOUT:",
        material_id
    )

    return 0


# ==========================================
# DEPOT OUTPUT
# ==========================================

def get_station_item_count(station, material_id):

    try:
        stacks = station.output.stacks()

    except Exception as error:

        print(
            "DEPOT OUTPUT READ FAILED:",
            material_id,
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

        if stack_item != material_id:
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


# ==========================================
# MATERIAL LOADING
# ==========================================

def load_supplied_material(
    drone,
    source_station,
    material_id,
    quantity
):

    loaded_total = 0
    waited = 0

    if quantity <= 0:
        return 0

    drone.set_status(
        "Waiting for agriculture supply loading"
    )

    while loaded_total < quantity and waited < REQUEST_TIMEOUT:

        if is_stalled(drone):

            print(
                "AGRICULTURE SUPPLY LOADING STOPPED:",
                material_id,
                drone.status()
            )

            return loaded_total

        output_count = get_station_item_count(
            source_station,
            material_id
        )

        if output_count is None or output_count <= 0:

            sleep(POLL_INTERVAL)
            waited += POLL_INTERVAL
            continue

        available_space = cargo.space_for(
            drone,
            material_id
        )

        if available_space <= 0:
            return loaded_total

        load_quantity = min(
            quantity - loaded_total,
            output_count,
            available_space
        )

        if load_quantity <= 0:

            sleep(POLL_INTERVAL)
            waited += POLL_INTERVAL
            continue

        moved = cargo.load(
            drone,
            material_id,
            load_quantity
        )

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
        ):

            print(
                "INVALID AGRICULTURE SUPPLY LOAD RESULT:",
                material_id,
                moved
            )

            return loaded_total

        if moved > 0:
            loaded_total += moved

        else:
            sleep(POLL_INTERVAL)
            waited += POLL_INTERVAL

    if loaded_total < quantity:

        print(
            "AGRICULTURE SUPPLY LOAD INCOMPLETE:",
            material_id,
            loaded_total,
            "/",
            quantity
        )

    return loaded_total


# ==========================================
# MATERIAL UNLOADING
# ==========================================

def unload_materials(drone):

    for material_id in MATERIALS:

        remaining = cargo.count(
            drone,
            material_id
        )

        if remaining <= 0:
            continue

        moved = cargo.unload(
            drone,
            material_id,
            remaining
        )

        after = cargo.count(
            drone,
            material_id
        )

        if after > 0 and (moved <= 0 or after >= remaining):

            print(
                "AGRICULTURE SUPPLY UNLOAD INCOMPLETE:",
                material_id,
                after
            )

    remaining = cargo.total_count(drone)

    if remaining > 0:

        print(
            "AGRICULTURE SUPPLY UNLOAD INCOMPLETE:",
            cargo.items(drone),
            remaining
        )

        return False

    return not is_stalled(drone)


# ==========================================
# DELIVERY
# ==========================================

def has_cargo(drone):
    return cargo.total_count(drone) > 0


def wait_for_home_output_empty(
    drone,
    home_station
):

    drone.set_status(
        "Waiting for home Depot automatic delivery"
    )

    while True:

        if is_stalled(drone):

            print(
                "HOME DEPOT OUTPUT WAIT STOPPED:",
                drone.status()
            )

            return False

        try:
            stacks = home_station.output.stacks()

        except Exception as error:

            print(
                "HOME DEPOT OUTPUT CHECK FAILED:",
                str(error)
            )

            sleep(POLL_INTERVAL)
            continue

        if not stacks:
            return True

        sleep(POLL_INTERVAL)


def wait_for_home_docking(
    drone,
    home_station
):

    drone.set_status(
        "Waiting for home Drone Station docking confirmation"
    )

    while True:

        if is_stalled(drone):

            print(
                "HOME STATION DOCK WAIT STOPPED:",
                drone.status()
            )

            return False

        if drone.current_station() != home_station.id:

            print(
                "HOME STATION DOCK CONFIRMATION LOST:",
                drone.current_station()
            )

            return False

        try:
            docked_ids = home_station.get_docked()

        except Exception as error:

            print(
                "HOME STATION DOCK CHECK FAILED:",
                str(error)
            )

            sleep(POLL_INTERVAL)
            continue

        if drone.id in docked_ids:
            return True

        sleep(POLL_INTERVAL)


def deliver_to_home(
    drone,
    home_station
):

    while has_cargo(drone):

        if not wait_for_home_output_empty(
            drone,
            home_station
        ):
            return False

        if not navigation.travel_to_station(
            drone,
            home_station.id,
            THROTTLE,
            POLL_INTERVAL
        ):

            print(
                "HOME STATION TRAVEL FAILED:",
                drone.status()
            )

            return False

        if not wait_for_home_docking(
            drone,
            home_station
        ):
            return False

        drone.set_status(
            "Waiting for agriculture supply unload permission"
        )

        result = client.unload_with_permission(
            drone,
            home_station.id,
            lambda: unload_materials(drone),
            POLL_INTERVAL
        )

        if not result:

            print("AGRICULTURE SUPPLY DELIVERY FAILED")
            return False

    return True


# ==========================================
# STARTUP CARGO RECOVERY
# ==========================================

def recover_existing_cargo(
    drone,
    home_station
):

    existing_count = cargo.total_count(
        drone
    )

    if existing_count <= 0:
        return True

    existing_items = cargo.items(
        drone
    )

    unsupported_items = [
        item_id
        for item_id in existing_items
        if item_id not in MATERIALS
    ]

    if unsupported_items:

        print(
            "STARTUP CARGO RECOVERY BLOCKED:",
            unsupported_items
        )

        return False

    print(
        "STARTUP CARGO RECOVERY:",
        existing_items,
        "TOTAL:",
        existing_count
    )

    if not deliver_to_home(
        drone,
        home_station
    ):
        return False

    remaining = cargo.total_count(
        drone
    )

    if remaining > 0:

        print(
            "STARTUP CARGO RECOVERY INCOMPLETE:",
            cargo.items(drone),
            remaining
        )

        return False

    print("STARTUP CARGO RECOVERY COMPLETED")

    return True


# ==========================================
# MAIN
# ==========================================

def run(drone):

    print("=== AGRICULTURE SUPPLY COURIER v1.6 ===")

    home_station = resolve_drone_station(
        HOME_OUTPOST_ID
    )

    source_station = resolve_drone_station(
        SOURCE_OUTPOST_ID
    )

    service_station = resolve_service_station(
        HOME_OUTPOST_ID
    )

    if (
        home_station is None
        or source_station is None
        or service_station is None
    ):

        print("COMPONENT RESOLUTION FAILED")
        return

    if not service.charge_at_station(
        drone,
        service_station,
        THROTTLE,
        CHARGE_TARGET,
        POLL_INTERVAL
    ):

        print("INITIAL CHARGING FAILED")
        return

    if not recover_existing_cargo(
        drone,
        home_station
    ):

        print("STARTUP CARGO RECOVERY BLOCKED")
        return

    at_source = False

    while True:

        # ----------------------------------
        # Check Home inventory.
        # ----------------------------------

        home_counts = get_home_material_counts()

        if home_counts is None:

            sleep(POLL_INTERVAL)
            continue

        needs_replenishment = [
            material_id
            for material_id in MATERIALS
            if home_counts[material_id] < HOME_STOCK_THRESHOLD
        ]

        if not needs_replenishment:

            drone.set_status(
                "Monitoring home agriculture supplies"
            )

            sleep(POLL_INTERVAL)
            continue

        # ----------------------------------
        # Check Source inventory.
        # All Storage Manager inventory is
        # included; no Warehouse-only filter.
        # ----------------------------------

        source_counts = get_source_material_counts()

        if source_counts is None:

            sleep(POLL_INTERVAL)
            continue

        if not any(
            source_counts[material_id] > 0
            for material_id in needs_replenishment
        ):

            drone.set_status(
                "Waiting for agriculture supplies"
            )

            sleep(POLL_INTERVAL)
            continue

        # ----------------------------------
        # Charge and travel to Source.
        # ----------------------------------

        if not at_source:

            if not service.charge_at_station(
                drone,
                service_station,
                THROTTLE,
                CHARGE_TARGET,
                POLL_INTERVAL
            ):

                print("PRE-DEPARTURE CHARGING FAILED")
                return

            drone.set_status(
                "Traveling to agriculture supply source"
            )

            if not navigation.travel_to_station(
                drone,
                source_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):

                print(
                    "SOURCE STATION TRAVEL FAILED:",
                    drone.status()
                )

                return

            at_source = True

        # ----------------------------------
        # Recheck inventory after arrival.
        # ----------------------------------

        home_counts = get_home_material_counts()

        if home_counts is None:

            sleep(POLL_INTERVAL)
            continue

        source_counts = get_source_material_counts()

        if source_counts is None:

            sleep(POLL_INTERVAL)
            continue

        # ----------------------------------
        # Request and load supplies.
        # ----------------------------------

        loaded_total = 0

        for material_id in MATERIALS:

            home_stock = home_counts[material_id]
            source_stock = source_counts[material_id]

            if home_stock >= HOME_STOCK_THRESHOLD:
                continue

            if source_stock <= 0:
                continue

            cargo_stock = cargo.count(
                drone,
                material_id
            )

            quantity_needed = max(
                0,
                HOME_STOCK_CAPACITY - home_stock - cargo_stock
            )

            if quantity_needed <= 0:
                continue

            available_space = cargo.space_for(
                drone,
                material_id
            )

            if (
                not isinstance(available_space, int)
                or isinstance(available_space, bool)
                or available_space <= 0
            ):

                break

            request_quantity = min(
                quantity_needed,
                available_space,
                source_stock
            )

            if request_quantity <= 0:
                continue

            supplied = request_material(
                drone,
                source_station.id,
                material_id,
                request_quantity
            )

            if supplied <= 0:
                continue

            loaded = load_supplied_material(
                drone,
                source_station,
                material_id,
                supplied
            )

            loaded_total += loaded

            # Do not wait at Source for material that
            # cannot fit in the remaining Cargo space.
            if loaded < supplied:

                break

            if cargo.space_for(
                drone,
                material_id
            ) <= 0:

                break

        # ----------------------------------
        # Return with all loaded Cargo.
        # The Depot handles remaining Output
        # after the Drone leaves the station.
        # ----------------------------------

        if loaded_total > 0:

            if not deliver_to_home(
                drone,
                home_station
            ):

                print("AGRICULTURE SUPPLY DELIVERY FAILED")
                return

            at_source = False

            if not service.charge_at_station(
                drone,
                service_station,
                THROTTLE,
                CHARGE_TARGET,
                POLL_INTERVAL
            ):

                print("POST-DELIVERY CHARGING FAILED")
                return

            print(
                "AGRICULTURE SUPPLY CYCLE COMPLETED:",
                loaded_total
            )

            continue

        # ----------------------------------
        # Nothing loaded.
        # Skip failed requests and retry the
        # Source inventory after a short wait.
        # ----------------------------------

        drone.set_status(
            "Waiting for agriculture supplies at source"
        )

        sleep(POLL_INTERVAL)


run(self)