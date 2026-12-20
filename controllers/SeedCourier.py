# ============================================================
# SEED COURIER v1.3
#
# DESIGN:
# - Deliver any seed cargo already aboard the Drone first.
# - Monitor all seed stocks in the home Warehouses.
# - Sort all seeds below the threshold by lowest stock.
# - Scan source Warehouse stock once.
# - Skip seeds with insufficient source stock.
# - Select the first seed with sufficient source stock.
# - Do not travel if no candidate can be supplied.
# - Request the configured quantity from the source Drone Station.
# - Load supplied seeds onto the Drone.
# - Deliver seeds to the home Drone Station.
# - Wait for automatic Depot-to-Warehouse delivery.
# - Recharge and repeat continuously.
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
# HOME WAREHOUSE INVENTORY
# ============================================================

def get_home_warehouse_counts(home_outpost_id):

    try:

        snapshot = get_outposts_snapshot([
            home_outpost_id
        ])

    except Exception as error:

        print(
            "HOME INVENTORY SCAN ERROR:",
            str(error)
        )

        return None

    if (
        not snapshot.get("success")
        or snapshot.get("errors")
        or home_outpost_id not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "HOME INVENTORY SCAN FAILED:",
            snapshot.get("errors")
        )

        return None

    counts = {
        item_id: 0
        for item_id in SEED_IDS
    }

    warehouse_count = 0

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != home_outpost_id:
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

        print("HOME WAREHOUSE NOT FOUND")

        return None

    return counts


# ============================================================
# SOURCE WAREHOUSE INVENTORY
# ============================================================

def get_source_warehouse_counts(source_outpost_id):

    try:

        snapshot = get_outposts_snapshot([
            source_outpost_id
        ])

    except Exception as error:

        print(
            "SOURCE INVENTORY SCAN ERROR:",
            str(error)
        )

        return None

    if (
        not snapshot.get("success")
        or snapshot.get("errors")
        or source_outpost_id not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "SOURCE INVENTORY SCAN FAILED:",
            snapshot.get("errors")
        )

        return None

    counts = {
        item_id: 0
        for item_id in SEED_IDS
    }

    warehouse_count = 0

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != source_outpost_id:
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
                    "INVALID SOURCE SEED COUNT:",
                    item_id,
                    amount
                )

                return None

            counts[item_id] += amount

    if warehouse_count <= 0:

        print(
            "SOURCE WAREHOUSE NOT FOUND:",
            source_outpost_id
        )

        return None

    return counts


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

    if not candidates:
        return []

    candidates.sort(
        key=lambda entry: (
            entry[0],
            entry[1]
        )
    )

    return candidates


def select_available_seed(
    candidates,
    source_counts
):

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

        print(
            "SEED SELECTED:",
            item_id,
            "HOME:",
            home_stock,
            "SOURCE:",
            source_stock
        )

        return (
            home_stock,
            item_id
        )

    return None


# ============================================================
# EXISTING SEED CARGO
# ============================================================

def find_loaded_seed(drone):

    loaded_items = cargo.items(drone)

    for item_id in SEED_IDS:

        if item_id not in loaded_items:
            continue

        amount = cargo.count(
            drone,
            item_id
        )

        if amount > 0:
            return (
                item_id,
                amount
            )

    return None


# ============================================================
# DEPOT SUPPLY
# ============================================================

def request_seed(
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
            "SEED SUPPLY REQUEST FAILED:",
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
# MATERIAL LOADING
# ============================================================

def load_seed(drone, item_id, quantity):

    if quantity <= 0:
        return 0

    available_space = cargo.space_for(
        drone,
        item_id
    )

    load_quantity = min(
        quantity,
        available_space
    )

    if load_quantity <= 0:

        print(
            "DRONE CARGO HAS NO AVAILABLE SPACE:",
            item_id
        )

        return 0

    moved = cargo.load(
        drone,
        item_id,
        load_quantity
    )

    print(
        "SEED LOADED:",
        item_id,
        moved
    )

    return moved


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

def deliver_seed(
    drone,
    home_station,
    home_outpost_id,
    item_id
):

    loaded = cargo.count(
        drone,
        item_id
    )

    if loaded <= 0:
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

    print("HOME STATION ARRIVED")

    # Capture Warehouse stock before unloading.
    counts = get_home_warehouse_counts(
        home_outpost_id
    )

    if counts is None:

        print("HOME WAREHOUSE CHECK FAILED")

        return False

    previous_stock = counts.get(
        item_id,
        0
    )

    drone.set_status(
        "Waiting for home Depot unload permission"
    )

    result = client.unload_with_permission(
        drone,
        home_station.id,
        lambda: unload_seed(
            drone,
            item_id
        ),
        POLL_INTERVAL
    )

    if not result:

        print(
            "HOME SEED DELIVERY FAILED:",
            item_id
        )

        return False

    print(
        "HOME DEPOT UNLOAD COMPLETED:",
        item_id,
        loaded
    )

    # The Depot Controller automatically transfers
    # its output to a Warehouse after the Drone departs.
    if not wait_for_warehouse_delivery(
        drone,
        home_outpost_id,
        item_id,
        previous_stock,
        loaded
    ):
        return False

    return True


# ============================================================
# MAIN
# ============================================================

def run(drone):

    print("=== SEED COURIER v1.3 ===")

    print("SOURCE:", SOURCE_OUTPOST_ID)
    print("THRESHOLD:", STOCK_THRESHOLD)
    print("REPLENISH:", REPLENISH_QUANTITY)
    print("SEED TYPES:", len(SEED_IDS))

    # Resolve home dynamically.
    home_outpost = get_home_outpost_reference()

    if home_outpost is None:

        print("HOME OUTPOST NOT FOUND")

        return

    home_outpost_id = home_outpost.id

    # Resolve source Outpost.
    source_outpost = get_component(
        SOURCE_OUTPOST_ID
    )

    if source_outpost is None:

        print(
            "SOURCE OUTPOST NOT FOUND:",
            SOURCE_OUTPOST_ID
        )

        return

    # Resolve Drone Stations.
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
        # Deliver any seed cargo already
        # aboard the Drone before selecting
        # another seed for replenishment.
        # ----------------------------------

        loaded_seed = find_loaded_seed(drone)

        if loaded_seed is not None:

            item_id, loaded = loaded_seed

            print(
                "EXISTING SEED CARGO FOUND:",
                item_id,
                loaded
            )

            if not deliver_seed(
                drone,
                home_station,
                home_outpost_id,
                item_id
            ):

                print(
                    "EXISTING SEED DELIVERY FAILED:",
                    item_id
                )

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

            print(
                "EXISTING SEED DELIVERY COMPLETED:",
                item_id,
                loaded
            )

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
        # Check all candidate seeds against
        # one Source Warehouse snapshot.
        # ----------------------------------

        source_counts = get_source_warehouse_counts(
            SOURCE_OUTPOST_ID
        )

        if source_counts is None:

            print(
                "SOURCE STOCK UNKNOWN:",
                "SEED SELECTION CANCELLED"
            )

            sleep(POLL_INTERVAL)

            continue

        selected = select_available_seed(
            candidates,
            source_counts
        )

        if selected is None:

            print(
                "NO SEED CAN BE SUPPLIED:",
                "ALL CANDIDATES SKIPPED"
            )

            sleep(POLL_INTERVAL)

            continue

        current_stock, item_id = selected

        print(
            "LOWEST AVAILABLE SEED:",
            item_id,
            current_stock
        )

        # ----------------------------------
        # Check cargo capacity.
        # ----------------------------------

        available_space = cargo.space_for(
            drone,
            item_id
        )

        if available_space < REPLENISH_QUANTITY:

            print(
                "INSUFFICIENT DRONE CARGO SPACE:",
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
            "Traveling to seed source: " + item_id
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
        # Recheck home Warehouse stock.
        # ----------------------------------

        counts = get_home_warehouse_counts(
            home_outpost_id
        )

        if counts is None:

            print("HOME STOCK RECHECK FAILED")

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

            if not navigation.travel_to_station(
                drone,
                home_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):

                print("RETURN HOME FAILED")

                return

            continue

        # ----------------------------------
        # Request configured quantity from
        # source Depot.
        # ----------------------------------

        supplied = request_seed(
            drone,
            source_station.id,
            item_id,
            REPLENISH_QUANTITY
        )

        if supplied <= 0:

            print(
                "NO SEED SUPPLIED:",
                item_id
            )

            if not navigation.travel_to_station(
                drone,
                home_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):

                print("RETURN HOME FAILED")

                return

            continue

        # ----------------------------------
        # Load supplied seeds.
        # ----------------------------------

        loaded = load_seed(
            drone,
            item_id,
            supplied
        )

        if loaded <= 0:

            print(
                "SEED LOADING FAILED:",
                item_id
            )

            return

        if loaded != supplied:

            print(
                "PARTIAL SEED LOAD:",
                item_id,
                "SUPPLIED:",
                supplied,
                "LOADED:",
                loaded
            )

        # ----------------------------------
        # Deliver to home Depot.
        # ----------------------------------

        if not deliver_seed(
            drone,
            home_station,
            home_outpost_id,
            item_id
        ):

            print(
                "SEED DELIVERY FAILED:",
                item_id
            )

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
            item_id,
            loaded
        )


run(self)