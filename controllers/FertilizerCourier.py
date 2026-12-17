
# ==========================================
# FERTILIZER COURIER v1.0
#
# DESIGN:
# - Monitor fertilizer stock at the home outpost.
# - Travel to the source Depot when home stock is below threshold.
# - Recheck home stock after arriving at the source Depot.
# - Request only the amount needed to fill home stock to capacity.
# - Load the supplied fertilizer from the Drone Station.
# - Deliver fertilizer to the home Drone Station.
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

FERTILIZER_ID = "fertilizer"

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

def get_home_fertilizer_count():

    try:

        snapshot = get_outposts_snapshot([
            HOME_OUTPOST_ID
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
        or HOME_OUTPOST_ID not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        print(
            "HOME INVENTORY SCAN FAILED:",
            snapshot.get("errors")
        )

        return None

    count = get_outpost_counts(
        HOME_OUTPOST_ID,
        FERTILIZER_ID,
        snapshot
    )

    if (
        not isinstance(count, int)
        or isinstance(count, bool)
        or count < 0
    ):

        print(
            "INVALID HOME FERTILIZER COUNT:",
            count
        )

        return None

    return count


# ==========================================
# DEPOT SUPPLY
# ==========================================

def request_fertilizer(
    drone,
    depot_id,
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
        FERTILIZER_ID,
        quantity
    )

    if not request.get("success"):

        print(
            "FERTILIZER SUPPLY REQUEST FAILED:",
            request.get("status"),
            request.get("message")
        )

        return 0

    print(
        "FERTILIZER SUPPLY REQUESTED:",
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
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
        ):

            print("INVALID SUPPLY QUANTITY:", moved)
            return 0

        print(
            "DEPOT SUPPLY RESULT:",
            result.get("status"),
            "MOVED:",
            moved
        )

        return moved


# ==========================================
# MATERIAL LOADING
# ==========================================

def load_fertilizer(drone, quantity):

    if quantity <= 0:
        return 0

    available_space = cargo.space_for(
        drone,
        FERTILIZER_ID
    )

    load_quantity = min(
        quantity,
        available_space
    )

    if load_quantity <= 0:

        print("DRONE CARGO HAS NO AVAILABLE SPACE")
        return 0

    moved = cargo.load(
        drone,
        FERTILIZER_ID,
        load_quantity
    )

    print(
        "FERTILIZER LOADED:",
        moved
    )

    return moved


# ==========================================
# MATERIAL UNLOADING
# ==========================================

def unload_fertilizer(drone):

    while True:

        remaining = cargo.count(
            drone,
            FERTILIZER_ID
        )

        if remaining <= 0:
            return True

        moved = cargo.unload(
            drone,
            FERTILIZER_ID,
            remaining
        )

        after = cargo.count(
            drone,
            FERTILIZER_ID
        )

        if after <= 0:
            return True

        if moved <= 0 or after >= remaining:

            print(
                "FERTILIZER UNLOAD MADE NO PROGRESS:",
                after
            )

            return False


# ==========================================
# DELIVERY
# ==========================================

def deliver_to_home(
    drone,
    home_station
):

    if cargo.count(
        drone,
        FERTILIZER_ID
    ) <= 0:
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

    drone.set_status(
        "Waiting for home Depot unload permission"
    )

    result = client.unload_with_permission(
        drone,
        home_station.id,
        lambda: unload_fertilizer(drone),
        POLL_INTERVAL
    )

    if not result:

        print("HOME FERTILIZER DELIVERY FAILED")
        return False

    print("HOME FERTILIZER DELIVERY COMPLETED")

    return True


# ==========================================
# MAIN
# ==========================================

def run(drone):

    print("=== FERTILIZER COURIER v1.0 ===")

    print("HOME:", HOME_OUTPOST_ID)
    print("SOURCE:", SOURCE_OUTPOST_ID)
    print("ITEM:", FERTILIZER_ID)
    print("THRESHOLD:", HOME_STOCK_THRESHOLD)
    print("CAPACITY:", HOME_STOCK_CAPACITY)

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
        # Monitor home stock.
        # ----------------------------------

        home_stock = get_home_fertilizer_count()

        if home_stock is None:

            sleep(POLL_INTERVAL)
            continue

        print(
            "HOME FERTILIZER STOCK:",
            home_stock
        )

        if home_stock >= HOME_STOCK_THRESHOLD:

            drone.set_status(
                "Monitoring home fertilizer stock"
            )

            sleep(POLL_INTERVAL)
            continue

        print("FERTILIZER STOCK BELOW THRESHOLD")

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
            "Traveling to fertilizer source"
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

        home_stock = get_home_fertilizer_count()

        if home_stock is None:

            print("HOME STOCK RECHECK FAILED")
            return

        print(
            "HOME STOCK AT SOURCE ARRIVAL:",
            home_stock
        )

        quantity_needed = max(
            0,
            HOME_STOCK_CAPACITY - home_stock
        )

        if quantity_needed <= 0:

            print("HOME STOCK ALREADY AT CAPACITY")

            if not navigation.travel_to_station(
                drone,
                home_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):

                print("RETURN HOME FAILED")
                return

            continue

        # Limit request to the Drone's available cargo space.
        available_space = cargo.space_for(
            drone,
            FERTILIZER_ID
        )

        request_quantity = min(
            quantity_needed,
            available_space
        )

        if request_quantity <= 0:

            print("NO AVAILABLE DRONE CARGO SPACE")
            return

        print(
            "FERTILIZER REQUIRED:",
            quantity_needed
        )

        print(
            "FERTILIZER REQUEST:",
            request_quantity
        )

        # ----------------------------------
        # Request supply from Depot.
        # ----------------------------------

        supplied = request_fertilizer(
            drone,
            source_station.id,
            request_quantity
        )

        if supplied <= 0:

            print("NO FERTILIZER SUPPLIED")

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
        # Load from Drone Station output.
        # ----------------------------------

        loaded = load_fertilizer(
            drone,
            supplied
        )

        if loaded <= 0:

            print("FERTILIZER LOADING FAILED")
            return

        # ----------------------------------
        # Deliver to home.
        # ----------------------------------

        if not deliver_to_home(
            drone,
            home_station
        ):

            print("FERTILIZER DELIVERY FAILED")
            return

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

            print("POST-DELIVERY CHARGE FAILED")
            return

        print(
            "FERTILIZER COURIER CYCLE COMPLETED:",
            loaded
        )
