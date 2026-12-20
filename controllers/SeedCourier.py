# ============================================================
# SEED COURIER v1.4
#
# DESIGN:
# - Monitor home seed stocks.
# - Select low-stock seeds with sufficient source inventory.
# - Request and load each seed type before the next request.
# - Use a separate Cargo Pod for each seed type.
# - Deliver all loaded seeds together.
# - Recharge and repeat.
# ============================================================

from storage.core.equipment import (
    get_home_outpost_reference,
)

from storage.core.query import (
    get_outposts_snapshot,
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

SOURCE_OUTPOST_ID = "outpost_11"

STOCK_THRESHOLD = 1800
REPLENISH_QUANTITY = 200

DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
)

CARGO_POD_MODULE_IDS = (
    "cargo_pod_small",
    "cargo_pod_medium",
    "cargo_pod_large",
)

THROTTLE = 1.0
POLL_INTERVAL = 5
CHARGE_TARGET = 1.0


# ============================================================
# SEED IDS
# ============================================================

SEED_IDS = (
    "seed_sunpetal",
    "seed_shadeleaf",
    "seed_dewmoss",
    "seed_lonethorn",
    "seed_packfern",
    "seed_twinvine",
    "seed_spitebud",
    "seed_sunspur",
    "seed_glowvine",
    "seed_crowncap",
    "seed_pondmoss",
    "seed_saltbloom",
    "seed_brinethorn",
    "seed_saltmate",
    "seed_grandbloom",
)


# ============================================================
# COMPONENT RESOLUTION
# ============================================================

def resolve_drone_station(outpost):

    if outpost is None:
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
            outpost.id,
            len(stations)
        )

        return None

    return stations[0]


def get_cargo_pod_count(drone):

    count = 0

    for slot in drone.modules():

        if slot.module_id in CARGO_POD_MODULE_IDS:
            count += 1

    return count


def resolve_service_station(outpost):

    if outpost is None:
        return None

    refs = outpost.buildings(
        "drone_service_station"
    )

    if len(refs) != 1:

        print(
            "INVALID SERVICE STATION COUNT:",
            outpost.id,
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


# ============================================================
# WAREHOUSE INVENTORY
# ============================================================

def get_warehouse_counts(outpost_id, label):

    try:

        snapshot = get_outposts_snapshot([
            outpost_id
        ])

    except Exception as error:

        print(
            label,
            "INVENTORY SCAN ERROR:",
            str(error)
        )

        return None

    if (
        not snapshot.get("success")
        or snapshot.get("errors")
        or outpost_id not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            label,
            "INVENTORY SCAN FAILED:",
            snapshot.get("errors")
        )

        return None

    counts = {
        item_id: 0
        for item_id in SEED_IDS
    }

    warehouse_count = 0

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != outpost_id:
            continue

        if equipment.get("type") != "warehouse":
            continue

        if not equipment.get("powered"):
            continue

        warehouse_count += 1

        for stack in equipment.get("stacks", []):

            item_id = stack.get("item_id")

            if item_id not in counts:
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
                    "INVALID WAREHOUSE SEED COUNT:",
                    item_id,
                    amount
                )

                return None

            counts[item_id] += amount

    if warehouse_count <= 0:

        print(
            label,
            "WAREHOUSE NOT FOUND:",
            outpost_id
        )

        return None

    return counts


def get_home_warehouse_counts(home_outpost_id):

    return get_warehouse_counts(
        home_outpost_id,
        "HOME"
    )


def get_source_warehouse_counts(source_outpost_id):

    return get_warehouse_counts(
        source_outpost_id,
        "SOURCE"
    )


# ============================================================
# SEED SELECTION
# ============================================================

def select_seed(counts):

    candidates = []

    for item_id in SEED_IDS:

        stock = counts.get(item_id)

        if (
            not isinstance(stock, int)
            or isinstance(stock, bool)
            or stock < 0
        ):

            print(
                "INVALID SEED STOCK:",
                item_id,
                stock
            )

            return None

        if stock < STOCK_THRESHOLD:

            candidates.append((
                stock,
                item_id
            ))

    candidates.sort(
        key=lambda entry: (
            entry[0],
            entry[1]
        )
    )

    return candidates


def select_available_seeds(
    candidates,
    source_counts
):

    available = []

    for home_stock, item_id in candidates:

        source_stock = source_counts.get(
            item_id
        )

        if (
            not isinstance(source_stock, int)
            or isinstance(source_stock, bool)
            or source_stock < 0
        ):

            print(
                "INVALID SOURCE SEED STOCK:",
                item_id,
                source_stock
            )

            return None

        print(
            "CHECKING SEED SOURCE:",
            item_id,
            "HOME:",
            home_stock,
            "SOURCE:",
            source_stock
        )

        if source_stock < REPLENISH_QUANTITY:

            print(
                "SEED SKIPPED - INSUFFICIENT SOURCE STOCK:",
                item_id,
                "REQUIRED:",
                REPLENISH_QUANTITY,
                "AVAILABLE:",
                source_stock
            )

            continue

        available.append((
            home_stock,
            item_id,
            source_stock
        ))

    return available


# ============================================================
# CARGO INVENTORY
# ============================================================

def find_loaded_seeds(drone):

    loaded = []

    for item_id in SEED_IDS:

        amount = cargo.count(
            drone,
            item_id
        )

        if amount > 0:
            loaded.append((
                item_id,
                amount
            ))

    return loaded


# ============================================================
# DRONE STATION OUTPUT
# ============================================================

def get_station_output_count(
    station,
    item_id
):

    try:

        stacks = station.output.stacks()

    except Exception as error:

        print(
            "SOURCE STATION OUTPUT SCAN ERROR:",
            item_id,
            str(error)
        )

        return None

    total = 0

    for stack in stacks:

        if stack.id != item_id:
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


# ============================================================
# DEPOT SUPPLY REQUEST
# ============================================================

def request_seed(
    drone,
    depot_id,
    item_id,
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
        item_id,
        quantity
    )

    if not request.get("success"):

        print(
            "SEED SUPPLY REQUEST FAILED:",
            item_id,
            request.get("status"),
            request.get("message")
        )

        return 0

    print(
        "SEED SUPPLY REQUESTED:",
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

            print(
                "INVALID SUPPLY RESPONSE:",
                item_id,
                validated.get("status")
            )

            return 0

        result = validated.get("message", {})

        moved = result.get("moved", 0)

        if (
            result.get("item_id") != item_id
            or not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > quantity
        ):

            print(
                "INVALID SEED SUPPLY RESULT:",
                item_id,
                moved
            )

            return 0

        print(
            "SEED SUPPLY RESULT:",
            item_id,
            result.get("status"),
            "MOVED:",
            moved
        )

        return moved


# ============================================================
# LOAD ONE SEED TYPE
# ============================================================

def load_seed(
    drone,
    source_station,
    item_id,
    supplied
):

    if supplied <= 0:
        return 0

    print(
        "WAITING FOR SEED AT STATION OUTPUT:",
        item_id,
        supplied
    )

    while True:

        if is_stalled(drone):

            print(
                "SEED LOADING STOPPED:",
                drone.status()
            )

            return 0

        output_count = get_station_output_count(
            source_station,
            item_id
        )

        if output_count is None:

            print(
                "SEED STATION OUTPUT UNKNOWN:",
                item_id
            )

            sleep(POLL_INTERVAL)

            continue

        cargo_before = cargo.count(
            drone,
            item_id
        )

        available_space = cargo.space_for(
            drone,
            item_id
        )

        load_quantity = min(
            supplied,
            output_count,
            available_space
        )

        if load_quantity <= 0:

            print(
                "SEED NOT READY TO LOAD:",
                item_id,
                "STATION OUTPUT:",
                output_count,
                "CARGO SPACE:",
                available_space
            )

            sleep(POLL_INTERVAL)

            continue

        print(
            "LOADING SEED:",
            item_id,
            load_quantity
        )

        reported_moved = cargo.load(
            drone,
            item_id,
            load_quantity
        )

        cargo_after = cargo.count(
            drone,
            item_id
        )

        loaded = max(
            0,
            cargo_after - cargo_before
        )

        output_after = get_station_output_count(
            source_station,
            item_id
        )

        print(
            "SEED LOAD RESULT:",
            item_id,
            "REPORTED:",
            reported_moved,
            "CARGO BEFORE:",
            cargo_before,
            "CARGO AFTER:",
            cargo_after,
            "OUTPUT BEFORE:",
            output_count,
            "OUTPUT AFTER:",
            output_after
        )

        if loaded > 0:

            print(
                "SEED LOADED:",
                item_id,
                loaded
            )

            return loaded

        print(
            "SEED LOAD NOT CONFIRMED - RETRYING:",
            item_id
        )

        sleep(POLL_INTERVAL)


def request_and_load_seed(
    drone,
    source_station,
    depot_id,
    item_id,
    quantity
):

    # Do not request the next seed until this one
    # has actually been loaded into Drone Cargo.

    supplied = request_seed(
        drone,
        depot_id,
        item_id,
        quantity
    )

    if supplied <= 0:

        print(
            "NO SEED SUPPLIED:",
            item_id
        )

        return 0

    loaded = load_seed(
        drone,
        source_station,
        item_id,
        supplied
    )

    if loaded <= 0:
        return 0

    if loaded < supplied:

        print(
            "PARTIAL SEED LOAD:",
            item_id,
            "SUPPLIED:",
            supplied,
            "LOADED:",
            loaded
        )

    print(
        "SEED TYPE COMPLETED:",
        item_id,
        "LOADED:",
        loaded
    )

    return loaded


# ============================================================
# MATERIAL UNLOADING
# ============================================================

def unload_seed(drone, item_id):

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
                "SEED UNLOAD MADE NO PROGRESS:",
                item_id,
                "REMAINING:",
                after
            )

            return False


def unload_all_seeds(drone):

    for item_id in SEED_IDS:

        if not unload_seed(
            drone,
            item_id
        ):
            return False

    return True


# ============================================================
# WAREHOUSE DELIVERY CONFIRMATION
# ============================================================

def wait_for_warehouse_delivery(
    drone,
    home_outpost_id,
    item_id,
    previous_stock,
    delivered
):

    target_stock = previous_stock + delivered

    drone.set_status(
        "Waiting for Warehouse delivery: " + item_id
    )

    while True:

        if is_stalled(drone):

            print(
                "WAREHOUSE DELIVERY WAIT STOPPED:",
                drone.status()
            )

            return False

        counts = get_home_warehouse_counts(
            home_outpost_id
        )

        if counts is None:

            sleep(POLL_INTERVAL)

            continue

        current_stock = counts.get(
            item_id,
            0
        )

        if current_stock >= target_stock:

            print(
                "WAREHOUSE DELIVERY CONFIRMED:",
                item_id,
                "STOCK:",
                current_stock
            )

            return True

        sleep(POLL_INTERVAL)


# ============================================================
# DELIVERY
# ============================================================

def deliver_seeds(
    drone,
    home_station,
    home_outpost_id
):

    loaded_seeds = find_loaded_seeds(drone)

    if not loaded_seeds:
        return True

    print(
        "DELIVERING SEED TYPES:",
        len(loaded_seeds)
    )

    for item_id, amount in loaded_seeds:

        print(
            "SEED CARGO:",
            item_id,
            amount
        )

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

    print("HOME STATION ARRIVED")

    counts = get_home_warehouse_counts(
        home_outpost_id
    )

    if counts is None:

        print("HOME WAREHOUSE CHECK FAILED")

        return False

    previous_stocks = {}

    for item_id, amount in loaded_seeds:

        previous_stocks[item_id] = counts.get(
            item_id,
            0
        )

    drone.set_status(
        "Waiting for home Depot unload permission"
    )

    result = client.unload_with_permission(
        drone,
        home_station.id,
        lambda: unload_all_seeds(drone),
        POLL_INTERVAL
    )

    if not result:

        print("HOME SEED DELIVERY FAILED")

        return False

    print("HOME DEPOT UNLOAD COMPLETED")

    for item_id, amount in loaded_seeds:

        if not wait_for_warehouse_delivery(
            drone,
            home_outpost_id,
            item_id,
            previous_stocks[item_id],
            amount
        ):
            return False

    return True


# ============================================================
# MAIN
# ============================================================

def run(drone):

    print("=== SEED COURIER v1.6 ===")

    print("SOURCE:", SOURCE_OUTPOST_ID)
    print("THRESHOLD:", STOCK_THRESHOLD)
    print("REPLENISH:", REPLENISH_QUANTITY)
    print("SEED TYPES:", len(SEED_IDS))

    home_outpost = get_home_outpost_reference()

    if home_outpost is None:

        print("HOME OUTPOST NOT FOUND")

        return

    home_outpost_id = home_outpost.id

    source_outpost = get_component(
        SOURCE_OUTPOST_ID
    )

    if source_outpost is None:

        print(
            "SOURCE OUTPOST NOT FOUND:",
            SOURCE_OUTPOST_ID
        )

        return

    home_station = resolve_drone_station(
        home_outpost
    )

    source_station = resolve_drone_station(
        source_outpost
    )

    service_station = resolve_service_station(
        home_outpost
    )

    if (
        home_station is None
        or source_station is None
        or service_station is None
    ):

        print("COMPONENT RESOLUTION FAILED")

        return

    print("HOME:", home_outpost_id)
    print("HOME STATION:", home_station.id)
    print("SOURCE STATION:", source_station.id)
    print("SERVICE STATION:", service_station.id)

    cargo_pod_count = get_cargo_pod_count(drone)

    print("CARGO PODS:", cargo_pod_count)

    if cargo_pod_count <= 0:

        print("NO CARGO PODS INSTALLED")

        return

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
        # Deliver any existing seed cargo.
        # ----------------------------------

        loaded_seeds = find_loaded_seeds(drone)

        if loaded_seeds:

            if not deliver_seeds(
                drone,
                home_station,
                home_outpost_id
            ):

                print("EXISTING SEED DELIVERY FAILED")

                return

            if not service.charge_at_station(
                drone,
                service_station,
                THROTTLE,
                CHARGE_TARGET,
                POLL_INTERVAL
            ):

                print("POST-DELIVERY CHARGE FAILED")

                return

            continue

        # ----------------------------------
        # Monitor home Warehouse stocks.
        # ----------------------------------

        counts = get_home_warehouse_counts(
            home_outpost_id
        )

        if counts is None:

            sleep(POLL_INTERVAL)

            continue

        candidates = select_seed(counts)

        if candidates is None:

            sleep(POLL_INTERVAL)

            continue

        if not candidates:

            drone.set_status(
                "Monitoring home seed stocks"
            )

            sleep(POLL_INTERVAL)

            continue

        print(
            "SEED CANDIDATES:",
            len(candidates)
        )

        # ----------------------------------
        # Check source Warehouse stock.
        # ----------------------------------

        source_counts = get_source_warehouse_counts(
            SOURCE_OUTPOST_ID
        )

        if source_counts is None:

            sleep(POLL_INTERVAL)

            continue

        available_seeds = select_available_seeds(
            candidates,
            source_counts
        )

        if available_seeds is None:

            sleep(POLL_INTERVAL)

            continue

        if not available_seeds:

            print("NO SEED CAN BE SUPPLIED")

            sleep(POLL_INTERVAL)

            continue

        # ----------------------------------
        # Charge and travel to source.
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

        drone.set_status(
            "Traveling to seed source"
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

        print("SOURCE STATION ARRIVED")

        # ----------------------------------
        # Recheck home stock after arrival.
        # ----------------------------------

        counts = get_home_warehouse_counts(
            home_outpost_id
        )

        if counts is None:

            print("HOME STOCK RECHECK FAILED")

            return

        # ----------------------------------
        # Request and load each seed type
        # completely before the next type.
        # ----------------------------------

        for home_stock, item_id, source_stock in available_seeds:

            loaded_types = len(
                find_loaded_seeds(drone)
            )

            if loaded_types >= cargo_pod_count:

                print(
                    "ALL CARGO PODS ASSIGNED:",
                    cargo_pod_count
                )

                break

            if is_stalled(drone):

                print(
                    "SEED LOADING STOPPED:",
                    drone.status()
                )

                return

            current_stock = counts.get(
                item_id,
                0
            )

            if current_stock >= STOCK_THRESHOLD:

                print(
                    "SEED NO LONGER BELOW THRESHOLD:",
                    item_id,
                    current_stock
                )

                continue

            total_cargo = cargo.total_count(drone)
            max_capacity = cargo.capacity(drone)

            remaining_capacity = max(
                0,
                max_capacity - total_cargo
            )

            item_capacity = cargo.space_for(
                drone,
                item_id
            )

            load_capacity = min(
                remaining_capacity,
                item_capacity
            )

            if load_capacity <= 0:

                print(
                    "NO CARGO SPACE FOR NEXT SEED:",
                    item_id
                )

                break

            request_quantity = min(
                REPLENISH_QUANTITY,
                source_stock,
                load_capacity
            )

            if request_quantity <= 0:
                continue

            print(
                "SEED LOAD PLAN:",
                item_id,
                "REQUEST:",
                request_quantity,
                "CARGO SPACE:",
                load_capacity
            )

            loaded = request_and_load_seed(
                drone,
                source_station,
                source_station.id,
                item_id,
                request_quantity
            )

            # Do not request another seed if this one
            # was not actually loaded into Drone Cargo.
            if loaded <= 0:

                print(
                    "SEED NOT LOADED - STOPPING NEXT REQUESTS:",
                    item_id
                )

                break

            print(
                "SEED CARGO TOTAL:",
                cargo.total_count(drone),
                "/",
                cargo.capacity(drone)
            )

        # ----------------------------------
        # Deliver all loaded seeds together.
        # ----------------------------------

        loaded_seeds = find_loaded_seeds(drone)

        if not loaded_seeds:

            print("NO SEEDS LOADED")

            sleep(POLL_INTERVAL)

            continue

        print(
            "SEED TYPES LOADED:",
            len(loaded_seeds)
        )

        if not deliver_seeds(
            drone,
            home_station,
            home_outpost_id
        ):

            print("SEED DELIVERY FAILED")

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
            "SEED COURIER CYCLE COMPLETED:",
            len(loaded_seeds),
            "SEED TYPES"
        )


run(self)