# ============================================================
# FORAGE COURIER v1.0
#
# DESIGN:
# - Monitor forage stock at outpost_19.
# - Start replenishment when stock falls below 400.
# - Travel to outpost_home.
# - Recount destination stock after arriving home.
# - Request forage in batches up to Depot capacity.
# - Load multiple batches without leaving the source station.
# - Deliver accumulated cargo in one trip.
# - Repeat trips until destination stock reaches 500.
# - Return to normal monitoring.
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

SOURCE_OUTPOST_ID = "outpost_home"
DESTINATION_OUTPOST_ID = "outpost_19"

ITEM_ID = "forage"

STOCK_THRESHOLD = 400
TARGET_STOCK = 500

# Maximum quantity per Depot supply request.
DEPOT_BATCH_CAPACITY = 200

THROTTLE = 1.0
POLL_INTERVAL = 5
CHARGE_TARGET = 1.0

DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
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


# ============================================================
# DESTINATION INVENTORY
# ============================================================

def get_destination_stock():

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
        (ITEM_ID,),
        snapshot
    )

    if not isinstance(counts, dict):
        return None

    count = counts.get(ITEM_ID, 0)

    if (
        not isinstance(count, (int, float))
        or isinstance(count, bool)
        or count < 0
    ):

        print(
            "INVALID FORAGE STOCK:",
            count
        )

        return None

    return count


# ============================================================
# DEPOT SUPPLY
# ============================================================

def request_forage(
    drone,
    depot_id,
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
        ITEM_ID,
        quantity
    )

    if not isinstance(request, dict) or not request.get("success"):

        print(
            "FORAGE SUPPLY REQUEST FAILED:",
            request.get("status")
            if isinstance(request, dict)
            else "INVALID REQUEST"
        )

        return 0

    print(
        "FORAGE SUPPLY REQUESTED:",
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

        if not isinstance(validated, dict):
            print("INVALID SUPPLY VALIDATION RESULT")
            return 0

        if not validated.get("success"):

            status = validated.get("status")

            if status == "unexpected_message":

                received = validated.get(
                    "received",
                    {}
                )

                print(
                    "IGNORING UNRELATED RESPONSE:",
                    received.get("type")
                    if isinstance(received, dict)
                    else None
                )

                continue

            print(
                "INVALID SUPPLY RESPONSE:",
                status
            )

            return 0

        result = validated.get("message", {})

        if not isinstance(result, dict):
            print("INVALID FORAGE SUPPLY MESSAGE")
            return 0

        moved = result.get("moved", 0)

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > quantity
        ):

            print(
                "INVALID FORAGE SUPPLY QUANTITY:",
                moved,
                "REQUESTED:",
                quantity
            )

            return 0

        print(
            "FORAGE SUPPLY RESULT:",
            result.get("status"),
            "MOVED:",
            moved,
            "REQUESTED:",
            quantity
        )

        return moved


# ============================================================
# DEPOT OUTPUT
# ============================================================

def get_station_item_count(station):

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

        if stack_item != ITEM_ID:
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

def load_forage(
    drone,
    source_station,
    quantity
):

    if quantity <= 0:
        return 0

    loaded_total = 0

    drone.set_status(
        "Waiting for forage Depot output"
    )

    while loaded_total < quantity:

        if is_stalled(drone):

            print(
                "FORAGE LOADING STOPPED:",
                drone.status()
            )

            return loaded_total

        station_count = get_station_item_count(
            source_station
        )

        if station_count is None:
            sleep(POLL_INTERVAL)
            continue

        remaining = quantity - loaded_total

        available_space = cargo.space_for(
            drone,
            ITEM_ID
        )

        if available_space <= 0:

            print(
                "FORAGE CARGO SPACE UNAVAILABLE:",
                available_space
            )

            return loaded_total

        load_amount = min(
            remaining,
            station_count,
            available_space
        )

        if load_amount <= 0:
            sleep(POLL_INTERVAL)
            continue

        moved = cargo.load(
            drone,
            ITEM_ID,
            load_amount
        )

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > load_amount
        ):

            print(
                "INVALID FORAGE LOAD RESULT:",
                moved
            )

            return loaded_total

        if moved > 0:
            loaded_total += moved
        else:
            sleep(POLL_INTERVAL)

    print(
        "FORAGE LOADED:",
        loaded_total
    )

    return loaded_total


# ============================================================
# COLLECT MULTIPLE DEPOT BATCHES
# ============================================================

def collect_forage_at_home(
    drone,
    source_station,
    required_quantity
):

    collected_total = 0

    print(
        "FORAGE COLLECTION STARTED:",
        "REQUIRED:",
        required_quantity,
        "BATCH CAPACITY:",
        DEPOT_BATCH_CAPACITY
    )

    while collected_total < required_quantity:

        if is_stalled(drone):

            print(
                "FORAGE COLLECTION STOPPED:",
                drone.status()
            )

            break

        available_space = cargo.space_for(
            drone,
            ITEM_ID
        )

        if available_space <= 0:

            print(
                "FORAGE CARGO CAPACITY REACHED:",
                collected_total
            )

            break

        remaining = required_quantity - collected_total

        request_quantity = min(
            remaining,
            available_space,
            DEPOT_BATCH_CAPACITY
        )

        if request_quantity <= 0:
            break

        print(
            "FORAGE BATCH REQUEST:",
            "BATCH:",
            request_quantity,
            "COLLECTED:",
            collected_total,
            "REMAINING:",
            remaining
        )

        supplied = request_forage(
            drone,
            source_station.id,
            request_quantity
        )

        if supplied <= 0:

            print(
                "FORAGE BATCH UNAVAILABLE:",
                "COLLECTED:",
                collected_total
            )

            break

        loaded = load_forage(
            drone,
            source_station,
            supplied
        )

        if loaded <= 0:

            print("FORAGE BATCH LOADING FAILED")
            break

        collected_total += loaded

        print(
            "FORAGE BATCH COMPLETED:",
            "LOADED:",
            loaded,
            "TOTAL:",
            collected_total,
            "REMAINING:",
            max(
                0,
                required_quantity - collected_total
            )
        )

        if loaded < supplied:

            print(
                "FORAGE BATCH PARTIALLY LOADED:",
                loaded,
                "SUPPLIED:",
                supplied
            )

            break

    print(
        "FORAGE COLLECTION COMPLETED:",
        collected_total,
        "OF",
        required_quantity
    )

    return collected_total


# ============================================================
# MATERIAL UNLOADING
# ============================================================

def unload_forage(drone):

    while True:

        remaining = cargo.count(
            drone,
            ITEM_ID
        )

        if remaining <= 0:
            return True

        moved = cargo.unload(
            drone,
            ITEM_ID,
            remaining
        )

        after = cargo.count(
            drone,
            ITEM_ID
        )

        if after <= 0:
            return True

        if moved <= 0 or after >= remaining:

            print(
                "FORAGE UNLOAD MADE NO PROGRESS:",
                "REMAINING:",
                after
            )

            return False


# ============================================================
# DEPOT DELIVERY
# ============================================================

def deliver_forage(
    drone,
    destination_station
):

    if cargo.count(drone, ITEM_ID) <= 0:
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
        "Waiting for forage Depot unload permission"
    )

    result = client.unload_with_permission(
        drone,
        destination_station.id,
        lambda: unload_forage(drone),
        POLL_INTERVAL
    )

    if not result:

        print("FORAGE DELIVERY FAILED")
        return False

    print("FORAGE UNLOADED")

    return True


# ============================================================
# DEPOT AUTOMATIC DELIVERY
# ============================================================

def wait_for_warehouse_delivery(
    drone,
    destination_station
):

    drone.set_status(
        "Waiting for Warehouse forage delivery"
    )

    while True:

        if is_stalled(drone):

            print(
                "WAREHOUSE DELIVERY WAIT STOPPED:",
                drone.status()
            )

            return False

        station_count = get_station_item_count(
            destination_station
        )

        if station_count is None:
            sleep(POLL_INTERVAL)
            continue

        if station_count <= 0:

            print(
                "FORAGE WAREHOUSE DELIVERY COMPLETED"
            )

            return True

        sleep(POLL_INTERVAL)


# ============================================================
# CHARGING
# ============================================================

def charge_drone(
    drone,
    service_station,
    label
):

    print(
        label,
        "STARTED"
    )

    result = service.charge_at_station(
        drone,
        service_station,
        THROTTLE,
        CHARGE_TARGET,
        POLL_INTERVAL
    )

    if not result:

        print(
            label,
            "FAILED:",
            drone.status()
        )

        return False

    print(
        label,
        "COMPLETED"
    )

    return True


# ============================================================
# MAIN
# ============================================================

def run(drone):

    print("=== FORAGE COURIER v1.2 ===")
    print("SOURCE:", SOURCE_OUTPOST_ID)
    print("DESTINATION:", DESTINATION_OUTPOST_ID)
    print("ITEM:", ITEM_ID)
    print("STOCK THRESHOLD:", STOCK_THRESHOLD)
    print("TARGET STOCK:", TARGET_STOCK)
    print("DEPOT BATCH CAPACITY:", DEPOT_BATCH_CAPACITY)

    source_station = resolve_drone_station(
        SOURCE_OUTPOST_ID
    )

    destination_station = resolve_drone_station(
        DESTINATION_OUTPOST_ID
    )

    service_station = resolve_service_station(
        DESTINATION_OUTPOST_ID
    )

    if (
        source_station is None
        or destination_station is None
        or service_station is None
    ):

        print("COMPONENT RESOLUTION FAILED")
        return

    print(
        "SOURCE STATION:",
        source_station.id
    )

    print(
        "DESTINATION STATION:",
        destination_station.id
    )

    print(
        "SERVICE STATION:",
        service_station.id
    )

    # ----------------------------------
    # Deliver any existing forage cargo.
    # ----------------------------------

    existing_items = cargo.items(drone)

    if existing_items:

        if (
            len(existing_items) != 1
            or existing_items[0] != ITEM_ID
        ):

            print(
                "UNEXPECTED EXISTING CARGO:",
                existing_items
            )

            return

        if not deliver_forage(
            drone,
            destination_station
        ):
            return

        if not wait_for_warehouse_delivery(
            drone,
            destination_station
        ):
            return

    # ----------------------------------
    # Initial charging.
    # ----------------------------------

    if not charge_drone(
        drone,
        service_station,
        "INITIAL CHARGE"
    ):
        return

    replenishing = False

    while True:

        # ----------------------------------
        # Monitor destination stock.
        # ----------------------------------

        current_stock = get_destination_stock()

        if current_stock is None:

            print(
                "FORAGE STOCK CHECK FAILED; RETRYING"
            )

            sleep(POLL_INTERVAL)
            continue

        print(
            "FORAGE CURRENT STOCK:",
            current_stock
        )

        if not replenishing:

            if current_stock >= STOCK_THRESHOLD:

                drone.set_status(
                    "Monitoring forage stock"
                )

                sleep(POLL_INTERVAL)
                continue

            replenishing = True

            print(
                "FORAGE REPLENISHMENT STARTED:",
                current_stock
            )

        # ----------------------------------
        # Stop replenishment at target.
        # ----------------------------------

        if current_stock >= TARGET_STOCK:

            replenishing = False

            print(
                "FORAGE TARGET REACHED:",
                current_stock
            )

            drone.set_status(
                "Monitoring forage stock"
            )

            sleep(POLL_INTERVAL)
            continue

        # ----------------------------------
        # Calculate required quantity.
        # ----------------------------------

        required_quantity = TARGET_STOCK - current_stock

        available_space = cargo.space_for(
            drone,
            ITEM_ID
        )

        if available_space <= 0:

            print(
                "FORAGE CARGO SPACE UNAVAILABLE:",
                available_space
            )

            return

        trip_quantity = min(
            required_quantity,
            available_space
        )

        print(
            "FORAGE REQUIRED:",
            required_quantity,
            "TRIP CAPACITY:",
            trip_quantity
        )

        # ----------------------------------
        # Charge before departure.
        # ----------------------------------

        if not charge_drone(
            drone,
            service_station,
            "PRE-DEPARTURE CHARGE"
        ):
            return

        # ----------------------------------
        # Travel to home.
        # ----------------------------------

        drone.set_status(
            "Traveling to forage source"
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
            "HOME ARRIVED:",
            source_station.id
        )

        # ----------------------------------
        # Recount destination stock on arrival.
        # ----------------------------------

        current_stock = get_destination_stock()

        if current_stock is None:

            print("DESTINATION STOCK RECHECK FAILED")
            return

        print(
            "FORAGE RECOUNT AT HOME:",
            current_stock
        )

        if current_stock >= TARGET_STOCK:

            print(
                "FORAGE TARGET ALREADY REACHED:",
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

            replenishing = False
            continue

        # ----------------------------------
        # Recalculate required quantity.
        # ----------------------------------

        required_quantity = TARGET_STOCK - current_stock

        available_space = cargo.space_for(
            drone,
            ITEM_ID
        )

        if available_space <= 0:

            print(
                "FORAGE CARGO SPACE UNAVAILABLE:",
                available_space
            )

            return

        trip_quantity = min(
            required_quantity,
            available_space
        )

        print(
            "FORAGE COLLECTION TARGET:",
            trip_quantity,
            "DESTINATION REQUIRED:",
            required_quantity
        )

        # ----------------------------------
        # Collect multiple batches at home.
        # Do not leave until collection ends.
        # ----------------------------------

        collected = collect_forage_at_home(
            drone,
            source_station,
            trip_quantity
        )

        if collected <= 0:

            print(
                "NO FORAGE COLLECTED; RETURNING TO DESTINATION"
            )

            if not navigation.travel_to_station(
                drone,
                destination_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):

                print("RETURN TO DESTINATION FAILED")
                return

            sleep(POLL_INTERVAL)
            continue

        # ----------------------------------
        # Deliver all accumulated forage.
        # ----------------------------------

        print(
            "FORAGE DEPARTING HOME:",
            collected
        )

        if not deliver_forage(
            drone,
            destination_station
        ):

            print("FORAGE DELIVERY FAILED")
            return

        # ----------------------------------
        # Wait for Warehouse delivery.
        # ----------------------------------

        if not wait_for_warehouse_delivery(
            drone,
            destination_station
        ):
            return

        # ----------------------------------
        # Recount after delivery.
        # ----------------------------------

        current_stock = get_destination_stock()

        if current_stock is None:

            print("POST-DELIVERY STOCK CHECK FAILED")
            return

        print(
            "FORAGE STOCK AFTER DELIVERY:",
            current_stock
        )

        remaining_quantity = max(
            0,
            TARGET_STOCK - current_stock
        )

        # ----------------------------------
        # Recharge before next trip.
        # ----------------------------------

        if not charge_drone(
            drone,
            service_station,
            "POST-DELIVERY CHARGE"
        ):
            return

        if current_stock >= TARGET_STOCK:

            replenishing = False

            print(
                "FORAGE REPLENISHMENT COMPLETED:",
                current_stock
            )

        else:

            replenishing = True

            print(
                "FORAGE STILL BELOW TARGET:",
                current_stock,
                "TARGET:",
                TARGET_STOCK,
                "REMAINING:",
                remaining_quantity
            )

        print(
            "FORAGE COURIER TRIP COMPLETED:",
            collected
        )

        if current_stock < TARGET_STOCK:

            print(
                "FORAGE NEXT TRIP REQUIRED:",
                remaining_quantity
            )


run(self)