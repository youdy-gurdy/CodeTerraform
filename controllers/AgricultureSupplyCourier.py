# ==========================================
# AGRICULTURE SUPPLY COURIER v1.0
#
# DESIGN:
# - Monitor agriculture supply stocks at the home outpost.
# - Travel to the source Depot when any home stock is below threshold.
# - Check source Warehouse stocks before departure.
# - Recheck home and source stocks after arriving at the source Depot.
# - Request only the amount needed and available.
# - Load supplied materials from the Drone Station.
# - Retry loading existing Drone Station output when necessary.
# - Skip unavailable materials and continue with the next material.
# - Do not travel when no supplies are available or loaded.
# - Deliver all loaded materials to the home Drone Station.
# - Repeat continuously.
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
        not snapshot.get("success")
        or snapshot.get("errors")
        or HOME_OUTPOST_ID not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "HOME AGRICULTURE SUPPLY SCAN FAILED:",
            snapshot.get("errors")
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
        not snapshot.get("success")
        or snapshot.get("errors")
        or SOURCE_OUTPOST_ID not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "SOURCE AGRICULTURE SUPPLY SCAN FAILED:",
            snapshot.get("errors")
        )

        return None

    counts = {
        material_id: 0
        for material_id in MATERIALS
    }

    warehouse_count = 0

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != SOURCE_OUTPOST_ID:
            continue

        if equipment.get("type") != "warehouse":
            continue

        if not equipment.get("powered"):
            continue

        warehouse_count += 1

        for stack in equipment.get("stacks", []):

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

    while True:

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


# ==========================================
# LOAD EXISTING DRONE STATION OUTPUT
# ==========================================

def load_existing_station_output(
    drone,
    source_station,
    home_counts
):

    loaded_total = 0
    output_total = 0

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

        output_total += output_stock

        if output_stock <= 0:
            continue

        quantity_needed = max(
            0,
            HOME_STOCK_CAPACITY - home_stock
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
            continue

        loaded = load_material(
            drone,
            source_station,
            material_id,
            load_quantity
        )

        loaded_total += loaded

    return loaded_total, output_total


# ==========================================
# MATERIAL UNLOADING
# ==========================================

def unload_materials(drone):

    for material_id in MATERIALS:

        while True:

            remaining = cargo.count(
                drone,
                material_id
            )

            if remaining <= 0:
                break

            moved = cargo.unload(
                drone,
                material_id,
                remaining
            )

            after = cargo.count(
                drone,
                material_id
            )

            if after <= 0:
                break

            if moved <= 0 or after >= remaining:

                print(
                    "AGRICULTURE SUPPLY UNLOAD MADE NO PROGRESS:",
                    material_id,
                    after
                )

                return False

    return True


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


def deliver_to_home(
    drone,
    home_station
):

    if not has_cargo(drone):
        return True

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

    print("HOME DRONE STATION ARRIVED")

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
# MAIN
# ==========================================

def run(drone):

    print("=== AGRICULTURE SUPPLY COURIER v1.0 ===")

    print("HOME OUTPOST:", HOME_OUTPOST_ID)
    print("SOURCE OUTPOST:", SOURCE_OUTPOST_ID)
    print("AGRICULTURE SUPPLIES:", MATERIALS)
    print("STOCK THRESHOLD:", HOME_STOCK_THRESHOLD)
    print("STOCK CAPACITY:", HOME_STOCK_CAPACITY)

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

    # Initial charging.
    if not service.charge_at_station(
        drone,
        service_station,
        THROTTLE,
        CHARGE_TARGET,
        POLL_INTERVAL
    ):

        print("INITIAL CHARGING FAILED")
        return

    at_source = False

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

        source_counts = get_source_material_counts()

        if source_counts is None:

            sleep(POLL_INTERVAL)
            continue

        available_materials = []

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

            quantity_needed = max(
                0,
                HOME_STOCK_CAPACITY - home_stock
            )

            if quantity_needed <= 0:
                continue

            available_space = cargo.space_for(
                drone,
                material_id
            )

            request_quantity = min(
                quantity_needed,
                available_space,
                source_stock
            )

            if request_quantity <= 0:

                print(
                    "AGRICULTURE SUPPLY SKIPPED - NO CARGO SPACE:",
                    material_id
                )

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

            supplied = request_material(
                drone,
                source_station.id,
                material_id,
                request_quantity
            )

            if supplied <= 0:

                print(
                    "AGRICULTURE SUPPLY UNAVAILABLE - SKIPPING:",
                    material_id
                )

                continue

            loaded = load_material(
                drone,
                source_station,
                material_id,
                supplied
            )

            if loaded <= 0:

                print(
                    "AGRICULTURE SUPPLY LOADING FAILED:",
                    material_id,
                    "SUPPLIED:",
                    supplied
                )

                continue

            loaded_total += loaded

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
