# ==========================================
# AGRICULTURE SUPPLY COURIER v1.4
#
# DESIGN:
# - Recover existing Drone Cargo at startup.
# - Replenish low agriculture supplies from a remote Warehouse.
# - Include existing Cargo in the Home stock capacity calculation.
# - Limit Depot requests to available drone cargo capacity.
# - Load each supplied quantity completely before the next request.
# - Skip a material when its Depot response times out.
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
# HOME INVENTORY
# ==========================================

def get_home_material_counts():

    try:

        snapshot = get_outposts_snapshot([
            HOME_OUTPOST_ID
        ])

    except Exception as error:

        print(
            "HOME AGRICULTURE SUPPLY SCAN ERROR:",
            str(error)
        )

        return None

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
        or HOME_OUTPOST_ID not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "HOME AGRICULTURE SUPPLY SCAN FAILED:",
            snapshot.get("errors")
            if isinstance(snapshot, dict)
            else "INVALID SNAPSHOT"
        )

        return None

    counts = {}

    for material_id in MATERIALS:

        count = get_outpost_counts(
            HOME_OUTPOST_ID,
            material_id,
            snapshot
        )

        if (
            not isinstance(count, int)
            or isinstance(count, bool)
            or count < 0
        ):

            print(
                "INVALID HOME AGRICULTURE SUPPLY COUNT:",
                material_id,
                count
            )

            return None

        counts[material_id] = count

    return counts


# ==========================================
# SOURCE WAREHOUSE INVENTORY
# ==========================================

def get_source_material_counts():

    try:

        snapshot = get_outposts_snapshot([
            SOURCE_OUTPOST_ID
        ])

    except Exception as error:

        print(
            "SOURCE AGRICULTURE SUPPLY SCAN ERROR:",
            str(error)
        )

        return None

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
        or SOURCE_OUTPOST_ID not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "SOURCE AGRICULTURE SUPPLY SCAN FAILED:",
            snapshot.get("errors")
            if isinstance(snapshot, dict)
            else "INVALID SNAPSHOT"
        )

        return None

    counts = {
        material_id: 0
        for material_id in MATERIALS
    }

    warehouse_count = 0

    for equipment in snapshot.get("equipment", []):

        if not isinstance(equipment, dict):
            continue

        if equipment.get("outpost_id") != SOURCE_OUTPOST_ID:
            continue

        if equipment.get("type") != "warehouse":
            continue

        if not equipment.get("powered"):
            continue

        warehouse_count += 1

        for stack in equipment.get("stacks", []):

            if not isinstance(stack, dict):
                continue

            material_id = stack.get("item_id")

            if material_id not in counts:
                continue

            if stack.get("properties") is not None:
                continue

            amount = stack.get("count", 0)

            if (
                not isinstance(amount, int)
                or isinstance(amount, bool)
                or amount < 0
            ):

                print(
                    "INVALID SOURCE AGRICULTURE SUPPLY COUNT:",
                    material_id,
                    amount
                )

                return None

            counts[material_id] += amount

    if warehouse_count <= 0:

        print(
            "SOURCE WAREHOUSE NOT FOUND:",
            SOURCE_OUTPOST_ID
        )

        return None

    return counts


# ==========================================
# DRONE STATION OUTPUT
# ==========================================

def get_station_output_count(
    station,
    material_id
):

    try:

        stacks = station.output.stacks()

    except Exception as error:

        print(
            "SOURCE STATION OUTPUT SCAN ERROR:",
            material_id,
            str(error)
        )

        return None

    total = 0

    for stack in stacks:

        if stack.id != material_id:
            continue

        if stack.properties is not None:
            continue

        amount = stack.count

        if (
            not isinstance(amount, int)
            or isinstance(amount, bool)
            or amount < 0
        ):
            return None

        total += amount

    return total


# ==========================================
# DEPOT SUPPLY
# ==========================================

def request_material(
    drone,
    depot_id,
    material_id,
    quantity
):

    comms = get_component("comms")

    if comms is None:
        print("SIGNAL BUS NOT FOUND")
        return 0

    if quantity <= 0:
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
            request.get("status"),
            request.get("message")
        )

        return 0

    print(
        "AGRICULTURE SUPPLY REQUESTED:",
        material_id,
        quantity
    )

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

        message = response.get("message")

        if not isinstance(message, dict):

            print("INVALID AGRICULTURE SUPPLY RESPONSE")
            return 0

        if get_response_type(response) != "supply_result":
            continue

        validated = validate_response(
            response,
            "supply_result",
            drone,
            depot_id
        )

        if not validated.get("success"):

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

        print(
            "AGRICULTURE SUPPLY RESULT:",
            material_id,
            result.get("status"),
            "SUPPLIED:",
            moved
        )

        return moved

    print(
        "AGRICULTURE SUPPLY RESPONSE TIMEOUT:",
        material_id,
        "WAITED:",
        waited
    )

    return 0


# ==========================================
# MATERIAL LOADING
# ==========================================

def load_material(
    drone,
    source_station,
    material_id,
    quantity
):

    if quantity <= 0:
        return 0

    available_space = cargo.space_for(
        drone,
        material_id
    )

    load_quantity = min(
        quantity,
        available_space
    )

    if load_quantity <= 0:

        print(
            "AGRICULTURE SUPPLY CARGO SPACE UNAVAILABLE:",
            material_id
        )

        return 0

    cargo_before = cargo.count(
        drone,
        material_id
    )

    output_before = get_station_output_count(
        source_station,
        material_id
    )

    reported_moved = cargo.load(
        drone,
        material_id,
        load_quantity
    )

    cargo_after = cargo.count(
        drone,
        material_id
    )

    output_after = get_station_output_count(
        source_station,
        material_id
    )

    moved = max(
        0,
        cargo_after - cargo_before
    )

    print(
        "AGRICULTURE SUPPLY LOAD RESULT:",
        material_id,
        "REPORTED:",
        reported_moved,
        "CARGO BEFORE:",
        cargo_before,
        "CARGO AFTER:",
        cargo_after,
        "OUTPUT BEFORE:",
        output_before,
        "OUTPUT AFTER:",
        output_after
    )

    return moved


def load_supplied_material(
    drone,
    source_station,
    material_id,
    quantity
):

    remaining = quantity
    loaded_total = 0

    while remaining > 0:

        if is_stalled(drone):

            print(
                "AGRICULTURE SUPPLY LOADING STOPPED:",
                material_id,
                remaining
            )

            return False, loaded_total

        output_stock = get_station_output_count(
            source_station,
            material_id
        )

        if output_stock is None:

            print(
                "AGRICULTURE SUPPLY OUTPUT CHECK FAILED:",
                material_id
            )

            sleep(POLL_INTERVAL)
            continue

        available_space = cargo.space_for(
            drone,
            material_id
        )

        load_quantity = min(
            remaining,
            output_stock,
            available_space
        )

        if load_quantity <= 0:

            drone.set_status(
                "Waiting for agriculture supply loading"
            )

            sleep(POLL_INTERVAL)
            continue

        loaded = load_material(
            drone,
            source_station,
            material_id,
            load_quantity
        )

        if loaded > load_quantity:
            loaded = load_quantity

        if loaded <= 0:

            print(
                "AGRICULTURE SUPPLY LOADING RETRY:",
                material_id,
                "REMAINING:",
                remaining
            )

            sleep(POLL_INTERVAL)
            continue

        remaining -= loaded
        loaded_total += loaded

        print(
            "AGRICULTURE SUPPLY LOADING PROGRESS:",
            material_id,
            "LOADED:",
            loaded,
            "REMAINING:",
            remaining
        )

    print(
        "AGRICULTURE SUPPLY LOADING COMPLETED:",
        material_id,
        quantity
    )

    return True, loaded_total


# ==========================================
# LOAD EXISTING DRONE STATION OUTPUT
# ==========================================

def load_existing_station_output(
    drone,
    source_station,
    home_counts
):

    loaded_total = 0
    remaining_output_total = 0

    for material_id in MATERIALS:

        home_stock = home_counts[material_id]

        if home_stock >= HOME_STOCK_THRESHOLD:
            continue

        output_stock = get_station_output_count(
            source_station,
            material_id
        )

        if output_stock is None:
            return None

        if output_stock <= 0:
            continue

        cargo_stock = cargo.count(
            drone,
            material_id
        )

        quantity_needed = max(
            0,
            HOME_STOCK_CAPACITY - home_stock - cargo_stock
        )

        available_space = cargo.space_for(
            drone,
            material_id
        )

        load_quantity = min(
            quantity_needed,
            output_stock,
            available_space
        )

        if load_quantity <= 0:
            remaining_output_total += output_stock
            continue

        completed, loaded = load_supplied_material(
            drone,
            source_station,
            material_id,
            load_quantity
        )

        if not completed:
            return None

        loaded_total += loaded

        remaining_output = get_station_output_count(
            source_station,
            material_id
        )

        if remaining_output is None:
            return None

        remaining_output_total += remaining_output

    return loaded_total, remaining_output_total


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
                "AGRICULTURE SUPPLY UNLOAD PAUSED:",
                material_id,
                after
            )

    return not is_stalled(drone)


# ==========================================
# DELIVERY
# ==========================================

def has_cargo(drone):

    for material_id in MATERIALS:

        if cargo.count(
            drone,
            material_id
        ) > 0:
            return True

    return False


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

    if not has_cargo(drone):
        return True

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
                "HOME STATION REDOCK FAILED:",
                drone.status()
            )

            return False

        if not wait_for_home_docking(
            drone,
            home_station
        ):

            return False

        print("HOME DRONE STATION DOCKED")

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

    print("AGRICULTURE SUPPLY DELIVERY COMPLETED")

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
        print("STARTUP CARGO: EMPTY")
        return True

    existing_items = cargo.items(
        drone
    )

    print(
        "STARTUP CARGO RECOVERY:",
        existing_items,
        "TOTAL:",
        existing_count
    )

    unsupported_items = [
        item_id
        for item_id in existing_items
        if item_id not in MATERIALS
    ]

    if unsupported_items:

        print(
            "STARTUP CARGO RECOVERY BLOCKED - UNSUPPORTED MATERIALS:",
            unsupported_items
        )

        return False

    if not deliver_to_home(
        drone,
        home_station
    ):

        print("STARTUP CARGO RECOVERY FAILED")
        return False

    remaining_count = cargo.total_count(
        drone
    )

    if remaining_count > 0:

        print(
            "STARTUP CARGO RECOVERY INCOMPLETE:",
            cargo.items(drone),
            "TOTAL:",
            remaining_count
        )

        return False

    print("STARTUP CARGO RECOVERY COMPLETED")

    return True


# ==========================================
# MAIN
# ==========================================

def run(drone):

    print("=== AGRICULTURE SUPPLY COURIER v1.4 ===")

    print("HOME OUTPOST:", HOME_OUTPOST_ID)
    print("SOURCE OUTPOST:", SOURCE_OUTPOST_ID)
    print("AGRICULTURE SUPPLIES:", MATERIALS)
    print("STOCK THRESHOLD:", HOME_STOCK_THRESHOLD)
    print("STOCK CAPACITY:", HOME_STOCK_CAPACITY)
    print("REQUEST TIMEOUT:", REQUEST_TIMEOUT)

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

    print("HOME DRONE STATION:", home_station.id)
    print("SOURCE DRONE STATION:", source_station.id)
    print("HOME SERVICE STATION:", service_station.id)

    if not service.charge_at_station(
        drone,
        service_station,
        THROTTLE,
        CHARGE_TARGET,
        POLL_INTERVAL
    ):

        print("INITIAL CHARGING FAILED")
        return

    # Recover cargo left by a previous run before
    # calculating any new agriculture supply demand.
    if not recover_existing_cargo(
        drone,
        home_station
    ):
        print("STARTUP CARGO RECOVERY BLOCKED - COURIER STOPPED")
        return

    at_source = False
    pending_station_output = False

    while True:

        # ----------------------------------
        # Monitor home agriculture supplies.
        # ----------------------------------

        home_counts = get_home_material_counts()

        if home_counts is None:

            sleep(POLL_INTERVAL)
            continue

        needs_replenishment = []

        for material_id in MATERIALS:

            stock = home_counts[material_id]

            print(
                "HOME AGRICULTURE SUPPLY STOCK:",
                material_id,
                stock
            )

            if stock < HOME_STOCK_THRESHOLD:
                needs_replenishment.append(material_id)

        if not needs_replenishment:

            drone.set_status(
                "Monitoring home agriculture supplies"
            )

            sleep(POLL_INTERVAL)
            continue

        print(
            "AGRICULTURE SUPPLIES BELOW THRESHOLD:",
            needs_replenishment
        )

        # ----------------------------------
        # Retry loading material already in
        # the source Drone Station output.
        # ----------------------------------

        if at_source:

            existing_load = load_existing_station_output(
                drone,
                source_station,
                home_counts
            )

            if existing_load is None:

                print(
                    "SOURCE STATION OUTPUT CHECK FAILED"
                )

                sleep(POLL_INTERVAL)
                continue

            existing_loaded, existing_output = existing_load
            pending_station_output = existing_output > 0

            if existing_loaded > 0:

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
                    existing_loaded
                )

                continue

            if existing_output > 0:

                print(
                    "AGRICULTURE SUPPLY OUTPUT STILL UNLOADED:",
                    existing_output,
                    "WAITING AT SOURCE"
                )

                drone.set_status(
                    "Waiting for agriculture supply loading"
                )

                sleep(POLL_INTERVAL)
                continue

        # ----------------------------------
        # Check source Warehouse stocks
        # before traveling.
        # ----------------------------------

        available_materials = []

        if pending_station_output:
            available_materials = list(needs_replenishment)

        else:
            source_counts = get_source_material_counts()

            if source_counts is None:

                sleep(POLL_INTERVAL)
                continue

            for material_id in needs_replenishment:

                source_stock = source_counts[material_id]

                print(
                    "SOURCE AGRICULTURE SUPPLY STOCK:",
                    material_id,
                    source_stock
                )

                if source_stock > 0:
                    available_materials.append(material_id)

        if not available_materials:

            print(
                "NO AGRICULTURE SUPPLIES AVAILABLE AT SOURCE:",
                "WAITING WITHOUT TRAVEL"
            )

            drone.set_status(
                "Waiting for agriculture supplies at source"
                if at_source
                else "Waiting for agriculture supplies"
            )

            sleep(POLL_INTERVAL)
            continue

        # ----------------------------------
        # Charge and travel only when at home.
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

            print("SOURCE DRONE STATION ARRIVED")

        # ----------------------------------
        # Recheck home and source stocks
        # after arrival.
        # ----------------------------------

        home_counts = get_home_material_counts()

        if home_counts is None:

            print("HOME AGRICULTURE SUPPLY RECHECK FAILED")
            return

        source_counts = get_source_material_counts()

        if source_counts is None:

            print("SOURCE AGRICULTURE SUPPLY RECHECK FAILED")
            sleep(POLL_INTERVAL)
            continue

        # ----------------------------------
        # Request and load agriculture supplies.
        # Request quantity never exceeds the
        # available cargo capacity.
        # ----------------------------------

        loaded_total = 0

        for material_id in MATERIALS:

            home_stock = home_counts[material_id]
            source_stock = source_counts[material_id]

            print(
                "HOME AGRICULTURE SUPPLY STOCK AT SOURCE ARRIVAL:",
                material_id,
                home_stock
            )

            print(
                "SOURCE AGRICULTURE SUPPLY STOCK AT SOURCE ARRIVAL:",
                material_id,
                source_stock
            )

            if home_stock >= HOME_STOCK_THRESHOLD:
                continue

            if source_stock <= 0:

                print(
                    "AGRICULTURE SUPPLY UNAVAILABLE - SKIPPING:",
                    material_id
                )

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

                print(
                    "AGRICULTURE SUPPLY SKIPPED - NO CARGO SPACE:",
                    material_id
                )

                continue

            request_quantity = min(
                quantity_needed,
                available_space,
                source_stock
            )

            if request_quantity <= 0:
                continue

            print(
                "AGRICULTURE SUPPLY REQUIRED:",
                material_id,
                quantity_needed
            )

            print(
                "AGRICULTURE SUPPLY REQUEST:",
                material_id,
                request_quantity
            )

            # ----------------------------------
            # Send one request only.
            # Timeout or failure skips this
            # material and advances to the next.
            # ----------------------------------

            supplied = request_material(
                drone,
                source_station.id,
                material_id,
                request_quantity
            )

            if supplied <= 0:

                print(
                    "AGRICULTURE SUPPLY REQUEST SKIPPED:",
                    material_id
                )

                continue

            # ----------------------------------
            # Load the entire supplied quantity
            # before requesting another material.
            # ----------------------------------

            completed, loaded = load_supplied_material(
                drone,
                source_station,
                material_id,
                supplied
            )

            if not completed:

                print(
                    "AGRICULTURE SUPPLY LOADING STOPPED:",
                    material_id
                )

                return

            loaded_total += loaded

            remaining_output = get_station_output_count(
                source_station,
                material_id
            )

            if remaining_output is None:
                pending_station_output = True

            elif remaining_output > 0:
                pending_station_output = True

        # ----------------------------------
        # Stay at source when nothing loaded.
        # Do not make an empty return trip.
        # ----------------------------------

        if loaded_total <= 0:

            print(
                "NO AGRICULTURE SUPPLIES LOADED:",
                "REMAINING AT SOURCE"
            )

            drone.set_status(
                "Waiting for agriculture supply loading"
            )

            sleep(POLL_INTERVAL)
            continue

        # ----------------------------------
        # Deliver all loaded agriculture supplies.
        # ----------------------------------

        if not deliver_to_home(
            drone,
            home_station
        ):

            print("AGRICULTURE SUPPLY DELIVERY FAILED")
            return

        at_source = False

        # ----------------------------------
        # Recharge before the next cycle.
        # ----------------------------------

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
            "AGRICULTURE SUPPLY COURIER CYCLE COMPLETED:",
            loaded_total
        )


run(self)