# ============================================================
# BIO REAGENT COURIER v1.0
#
# DESIGN:
# - Monitor reagent stocks at all five biome Outposts.
# - Select the Outpost containing the globally lowest-stock
#   reagent below the threshold.
# - Load up to the installed Cargo Pod count of reagent types.
# - Request each reagent from the Home Depot separately.
# - Load each supplied reagent before requesting the next.
# - Deliver all loaded reagents to one biome Outpost.
# - Confirm automatic Depot-to-Warehouse delivery.
# - Recover existing cargo at Home Depot on startup.
# - Recharge and repeat.
# ============================================================

from storage.core.query import (
    get_outposts_snapshot,
)

from storage.core.equipment import (
    get_home_outpost_reference,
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

STOCK_THRESHOLD = 100
REPLENISH_QUANTITY = 100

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
# BIOME OUTPOSTS
# ============================================================

BIOME_OUTPOSTS = (
    ("outpost_15", "Frozen"),
    ("outpost_12", "Coastal"),
    ("outpost_14", "Geothermal"),
    ("outpost_16", "Volcanic"),
    ("outpost_13", "Deep"),
)


# ============================================================
# REAGENT IDS
# ============================================================

REAGENT_IDS = (
    "alkaline_buffer",
    "cryo_solvent",
    "protein_marker",
    "chelating_agent",
    "enzyme_solution",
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


def resolve_biome_stations():

    stations = {}

    for outpost_id, biome_name in BIOME_OUTPOSTS:

        outpost = get_component(outpost_id)

        if outpost is None:

            print(
                "BIOME OUTPOST NOT FOUND:",
                biome_name,
                outpost_id
            )

            return None

        station = resolve_drone_station(outpost)

        if station is None:

            print(
                "BIOME DEPOT NOT FOUND:",
                biome_name,
                outpost_id
            )

            return None

        stations[outpost_id] = station

        print(
            "BIOME DEPOT DETECTED:",
            biome_name,
            station.id
        )

    return stations


def get_cargo_pod_count(drone):

    count = 0

    for slot in drone.modules():

        if slot.module_id in CARGO_POD_MODULE_IDS:
            count += 1

    return count


# ============================================================
# WAREHOUSE INVENTORY
# ============================================================

def get_warehouse_counts(outpost_ids):

    try:

        snapshot = get_outposts_snapshot(
            list(outpost_ids)
        )

    except Exception as error:

        print(
            "INVENTORY SCAN ERROR:",
            str(error)
        )

        return None

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
    ):

        print(
            "INVENTORY SCAN FAILED:",
            snapshot.get("errors")
            if isinstance(snapshot, dict)
            else "INVALID SNAPSHOT"
        )

        return None

    scanned = snapshot.get(
        "scanned_outposts",
        []
    )

    for outpost_id in outpost_ids:

        if outpost_id not in scanned:

            print(
                "OUTPOST NOT SCANNED:",
                outpost_id
            )

            return None

    counts = {
        outpost_id: {
            item_id: 0
            for item_id in REAGENT_IDS
        }
        for outpost_id in outpost_ids
    }

    warehouse_counts = {
        outpost_id: 0
        for outpost_id in outpost_ids
    }

    for equipment in snapshot.get("equipment", []):

        outpost_id = equipment.get("outpost_id")

        if outpost_id not in counts:
            continue

        if equipment.get("type") != "warehouse":
            continue

        if not equipment.get("powered"):
            continue

        warehouse_counts[outpost_id] += 1

        for stack in equipment.get("stacks", []):

            item_id = stack.get("item_id")

            if item_id not in REAGENT_IDS:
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
                    "INVALID REAGENT STOCK:",
                    outpost_id,
                    item_id,
                    amount
                )

                return None

            counts[outpost_id][item_id] += amount

    for outpost_id in outpost_ids:

        if warehouse_counts[outpost_id] <= 0:

            print(
                "WAREHOUSE NOT FOUND:",
                outpost_id
            )

            return None

    return counts


# ============================================================
# DESTINATION SELECTION
# ============================================================

def select_destination(counts, home_outpost_id):

    candidates = []

    for outpost_index, entry in enumerate(BIOME_OUTPOSTS):

        outpost_id, biome_name = entry

        for reagent_index, item_id in enumerate(REAGENT_IDS):

            stock = counts[outpost_id].get(
                item_id,
                0
            )

            if stock >= STOCK_THRESHOLD:
                continue

            home_stock = counts[home_outpost_id].get(
                item_id,
                0
            )

            if home_stock <= 0:
                continue

            candidates.append((
                stock,
                outpost_index,
                reagent_index,
                outpost_id,
                biome_name,
                item_id,
                home_stock
            ))

    if not candidates:
        return None

    candidates.sort(
        key=lambda entry: (
            entry[0],
            entry[1],
            entry[2]
        )
    )

    selected = candidates[0]

    print(
        "LOWEST REAGENT STOCK:",
        selected[4],
        selected[5],
        "STOCK:",
        selected[0]
    )

    return selected[3]


def select_destination_reagents(
    counts,
    home_outpost_id,
    destination_outpost_id,
    cargo_pod_count
):

    candidates = []

    for reagent_index, item_id in enumerate(REAGENT_IDS):

        destination_stock = counts[
            destination_outpost_id
        ].get(item_id, 0)

        home_stock = counts[
            home_outpost_id
        ].get(item_id, 0)

        if destination_stock >= STOCK_THRESHOLD:
            continue

        if home_stock <= 0:
            continue

        candidates.append((
            destination_stock,
            reagent_index,
            item_id
        ))

    candidates.sort(
        key=lambda entry: (
            entry[0],
            entry[1]
        )
    )

    selected = candidates[:cargo_pod_count]

    print(
        "DESTINATION REAGENT TYPES:",
        len(selected),
        "/",
        cargo_pod_count
    )

    for stock, reagent_index, item_id in selected:

        print(
            "REAGENT SELECTED:",
            item_id,
            "DESTINATION STOCK:",
            stock
        )

    return [
        item_id
        for stock, reagent_index, item_id in selected
    ]


# ============================================================
# CARGO INVENTORY
# ============================================================

def find_loaded_reagents(drone):

    loaded = []

    for item_id in REAGENT_IDS:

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


def get_remaining_cargo_capacity(drone, item_id):

    total_capacity = cargo.capacity(drone)
    total_count = cargo.total_count(drone)

    remaining_capacity = max(
        0,
        total_capacity - total_count
    )

    item_capacity = cargo.space_for(
        drone,
        item_id
    )

    return min(
        remaining_capacity,
        item_capacity
    )


# ============================================================
# DEPOT OUTPUT
# ============================================================

def get_station_item_count(station, item_id):

    try:

        stacks = station.output.stacks()

    except Exception as error:

        print(
            "DEPOT OUTPUT READ FAILED:",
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

def request_reagent(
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
            "REAGENT SUPPLY REQUEST FAILED:",
            item_id,
            request.get("status"),
            request.get("message")
        )

        return 0

    print(
        "REAGENT SUPPLY REQUESTED:",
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
                    "IGNORING UNRELATED DEPOT RESPONSE:",
                    received.get("type"),
                    received.get("depot_id")
                )

                continue

            print(
                "INVALID SUPPLY RESPONSE:",
                item_id,
                status
            )

            return 0

        result = validated.get(
            "message",
            {}
        )

        moved = result.get("moved", 0)

        if (
            result.get("item_id") != item_id
            or not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > quantity
        ):

            print(
                "INVALID REAGENT SUPPLY RESULT:",
                item_id,
                moved
            )

            return 0

        print(
            "REAGENT SUPPLY RESULT:",
            item_id,
            result.get("status"),
            "MOVED:",
            moved
        )

        return moved


# ============================================================
# LOAD REAGENT
# ============================================================

def load_reagent(
    drone,
    source_station,
    item_id,
    supplied
):

    if supplied <= 0:
        return 0

    loaded_total = 0

    drone.set_status(
        "Waiting for reagent Depot output: " + item_id
    )

    while loaded_total < supplied:

        if is_stalled(drone):

            print(
                "REAGENT LOADING STOPPED:",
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

        remaining = supplied - loaded_total

        available_space = get_remaining_cargo_capacity(
            drone,
            item_id
        )

        load_amount = min(
            remaining,
            station_count,
            available_space
        )

        if load_amount <= 0:

            sleep(POLL_INTERVAL)

            continue

        cargo_before = cargo.count(
            drone,
            item_id
        )

        drone.set_status(
            "Loading reagent: " + item_id
        )

        cargo.load(
            drone,
            item_id,
            load_amount
        )

        cargo_after = cargo.count(
            drone,
            item_id
        )

        loaded = max(
            0,
            cargo_after - cargo_before
        )

        if loaded > 0:

            loaded_total += loaded

            print(
                "REAGENT LOAD PROGRESS:",
                item_id,
                loaded_total,
                "/",
                supplied
            )

        else:

            sleep(POLL_INTERVAL)

    print(
        "REAGENT LOADED:",
        item_id,
        loaded_total
    )

    return loaded_total


# ============================================================
# REQUEST AND LOAD ONE REAGENT
# ============================================================

def request_and_load_reagent(
    drone,
    source_station,
    item_id,
    quantity
):

    supplied = request_reagent(
        drone,
        source_station.id,
        item_id,
        quantity
    )

    if supplied <= 0:

        print(
            "NO REAGENT SUPPLIED:",
            item_id
        )

        return 0

    loaded = load_reagent(
        drone,
        source_station,
        item_id,
        supplied
    )

    if loaded <= 0:

        print(
            "REAGENT SUPPLIED BUT NOT LOADED:",
            item_id,
            supplied
        )

        return -1

    if loaded < supplied:

        print(
            "PARTIAL REAGENT LOAD:",
            item_id,
            "SUPPLIED:",
            supplied,
            "LOADED:",
            loaded
        )

    return loaded


# ============================================================
# MATERIAL UNLOADING
# ============================================================

def unload_reagent_batch(drone, item_id, result):

    result["called"] = True

    remaining = cargo.count(
        drone,
        item_id
    )

    if remaining <= 0:
        result["moved"] = 0
        return True

    moved = cargo.unload(
        drone,
        item_id,
        remaining
    )

    result["moved"] = moved

    after = cargo.count(
        drone,
        item_id
    )

    print(
        "REAGENT UNLOAD BATCH:",
        item_id,
        "MOVED:",
        moved,
        "REMAINING:",
        after
    )

    # A partial unload is a successful batch.
    # The Depot lock must be released before the
    # next batch so automatic delivery can run.
    return moved > 0


def wait_for_depot_output_empty(
    drone,
    station
):

    drone.set_status(
        "Waiting for Depot automatic delivery"
    )

    while True:

        if is_stalled(drone):

            print(
                "DEPOT OUTPUT WAIT STOPPED:",
                drone.status()
            )

            return False

        try:
            stacks = station.output.stacks()

        except Exception as error:

            print(
                "DEPOT OUTPUT CHECK FAILED:",
                str(error)
            )

            sleep(POLL_INTERVAL)
            continue

        if not stacks:

            print("DEPOT OUTPUT EMPTY")
            return True

        sleep(POLL_INTERVAL)


# ============================================================
# WAREHOUSE DELIVERY CONFIRMATION
# ============================================================

def wait_for_warehouse_delivery(
    drone,
    outpost_id,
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

        counts = get_warehouse_counts([
            outpost_id
        ])

        if counts is None:

            sleep(POLL_INTERVAL)

            continue

        current_stock = counts[outpost_id].get(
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

def deliver_reagents(
    drone,
    destination_outpost_id,
    destination_station
):

    loaded_reagents = find_loaded_reagents(drone)

    if not loaded_reagents:
        return True

    print(
        "DELIVERING REAGENT TYPES:",
        len(loaded_reagents)
    )

    for item_id, amount in loaded_reagents:

        print(
            "REAGENT CARGO:",
            item_id,
            amount
        )

    # Process one successful unload batch per Depot
    # permission. Releasing the lock between batches
    # allows the Depot Controller to deliver its output
    # to the Warehouse before the Drone docks again.
    for item_id, amount in loaded_reagents:

        while cargo.count(drone, item_id) > 0:

            if is_stalled(drone):

                print(
                    "REAGENT DELIVERY STOPPED:",
                    drone.status()
                )

                return False

            counts = get_warehouse_counts([
                destination_outpost_id
            ])

            if counts is None:

                print(
                    "DESTINATION WAREHOUSE CHECK FAILED:",
                    destination_outpost_id
                )

                return False

            previous_stock = counts[
                destination_outpost_id
            ].get(item_id, 0)

            if not navigation.travel_to_station(
                drone,
                destination_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):

                print(
                    "DESTINATION STATION TRAVEL FAILED:",
                    destination_station.id,
                    drone.status()
                )

                return False

            print(
                "DESTINATION STATION ARRIVED:",
                destination_station.id
            )

            batch_result = {
                "called": False,
                "moved": 0,
            }

            drone.set_status(
                "Waiting for reagent Depot unload permission"
            )

            permission_result = client.unload_with_permission(
                drone,
                destination_station.id,
                lambda: unload_reagent_batch(
                    drone,
                    item_id,
                    batch_result
                ),
                POLL_INTERVAL
            )

            if not batch_result["called"]:

                print(
                    "REAGENT DEPOT UNLOAD PERMISSION FAILED:",
                    item_id
                )

                return False

            if batch_result["moved"] > 0:

                if not permission_result:

                    print(
                        "REAGENT UNLOAD COMPLETION FAILED:",
                        item_id,
                        "MOVED:",
                        batch_result["moved"]
                    )

                    return False

                if not wait_for_warehouse_delivery(
                    drone,
                    destination_outpost_id,
                    item_id,
                    previous_stock,
                    batch_result["moved"]
                ):
                    return False

                # Warehouse delivery is confirmed.
                # Do not wait for the entire Depot output
                # to become empty; other output stacks are
                # unrelated to this completed delivery.

            else:

                print(
                    "REAGENT UNLOAD BLOCKED:",
                    item_id,
                    "WAITING FOR DEPOT OUTPUT TO CLEAR"
                )

                # The unload callback ran but the Depot
                # accepted no cargo (for example target_full).
                # The client releases the lock and undocks;
                # wait for automatic delivery before retrying.
                if drone.current_station() != "":

                    if not navigation.undock(
                        drone,
                        POLL_INTERVAL
                    ):
                        print(
                            "DEPOT UNDOCK FAILED:",
                            drone.status()
                        )
                        return False

                if not wait_for_depot_output_empty(
                    drone,
                    destination_station
                ):
                    return False

                sleep(POLL_INTERVAL)

        print(
            "REAGENT DELIVERY COMPLETED:",
            item_id
        )

    if cargo.total_count(drone) > 0:

        print(
            "UNEXPECTED REMAINING CARGO:",
            cargo.items(drone)
        )

        return False

    print("REAGENT DEPOT UNLOAD COMPLETED")

    return True


# ============================================================
# STARTUP RECOVERY
# ============================================================

def recover_existing_cargo(
    drone,
    home_outpost_id,
    home_station
):

    existing_cargo = cargo.items(drone)

    if not existing_cargo:
        print("STARTUP CARGO: EMPTY")
        return True

    print(
        "STARTUP CARGO RECOVERY:",
        existing_cargo
    )

    print("RECOVERY DESTINATION:", home_station.id)

    # Reuse the normal Depot unload and Warehouse
    # confirmation flow to return leftover reagents.
    if not deliver_reagents(
        drone,
        home_outpost_id,
        home_station
    ):

        print("STARTUP CARGO RECOVERY FAILED")
        return False

    remaining_cargo = cargo.items(drone)

    if remaining_cargo:

        print(
            "STARTUP CARGO RECOVERY INCOMPLETE:",
            remaining_cargo
        )

        return False

    print("STARTUP CARGO RECOVERY COMPLETED")

    return True


# ============================================================
# MAIN
# ============================================================

def run(drone):

    print("=== BIO REAGENT COURIER v1.0 ===")
    print("STOCK THRESHOLD:", STOCK_THRESHOLD)
    print("REPLENISH QUANTITY:", REPLENISH_QUANTITY)
    print("BIOME OUTPOSTS:", len(BIOME_OUTPOSTS))
    print("REAGENT TYPES:", len(REAGENT_IDS))

    home_outpost = get_home_outpost_reference()

    if home_outpost is None:

        print("HOME OUTPOST NOT FOUND")

        return

    home_outpost_id = home_outpost.id

    home_station = resolve_drone_station(
        home_outpost
    )

    service_station = resolve_service_station(
        home_outpost
    )

    biome_stations = resolve_biome_stations()

    if (
        home_station is None
        or service_station is None
        or biome_stations is None
    ):

        print("COMPONENT RESOLUTION FAILED")

        return

    print("HOME OUTPOST:", home_outpost_id)
    print("HOME DEPOT:", home_station.id)
    print("SERVICE STATION:", service_station.id)

    cargo_pod_count = get_cargo_pod_count(drone)

    print("CARGO PODS:", cargo_pod_count)

    if cargo_pod_count <= 0:

        print("NO CARGO PODS INSTALLED")

        return

    # ------------------------------------------
    # Recover cargo left from the previous run.
    # ------------------------------------------

    if not recover_existing_cargo(
        drone,
        home_outpost_id,
        home_station
    ):

        print("STARTUP RECOVERY FAILED - STOPPING")

        return

    monitored_outposts = (
        home_outpost_id,
    ) + tuple(
        outpost_id
        for outpost_id, biome_name in BIOME_OUTPOSTS
    )

    # ------------------------------------------
    # Initial charge.
    # ------------------------------------------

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

        # --------------------------------------
        # Monitor all biome and Home warehouses.
        # --------------------------------------

        counts = get_warehouse_counts(
            monitored_outposts
        )

        if counts is None:

            sleep(POLL_INTERVAL)

            continue

        # --------------------------------------
        # Select the Outpost with the globally
        # lowest-stock reagent.
        # --------------------------------------

        destination_outpost_id = select_destination(
            counts,
            home_outpost_id
        )

        if destination_outpost_id is None:

            drone.set_status(
                "Monitoring biome reagent stocks"
            )

            sleep(POLL_INTERVAL)

            continue

        destination_station = biome_stations.get(
            destination_outpost_id
        )

        if destination_station is None:

            print(
                "DESTINATION STATION NOT FOUND:",
                destination_outpost_id
            )

            return

        # --------------------------------------
        # Select reagent types up to the number
        # of installed Cargo Pods.
        # --------------------------------------

        selected_reagents = select_destination_reagents(
            counts,
            home_outpost_id,
            destination_outpost_id,
            cargo_pod_count
        )

        if not selected_reagents:

            sleep(POLL_INTERVAL)

            continue

        # --------------------------------------
        # Charge at Home before loading.
        # --------------------------------------

        if not service.charge_at_station(
            drone,
            service_station,
            THROTTLE,
            CHARGE_TARGET,
            POLL_INTERVAL
        ):

            print("PRE-DEPARTURE CHARGE FAILED")

            return

        # --------------------------------------
        # Travel to Home Depot.
        # --------------------------------------

        if not navigation.travel_to_station(
            drone,
            home_station.id,
            THROTTLE,
            POLL_INTERVAL
        ):

            print(
                "HOME DEPOT TRAVEL FAILED:",
                drone.status()
            )

            return

        print("HOME DEPOT ARRIVED")

        # --------------------------------------
        # Recheck destination and Home stocks.
        # --------------------------------------

        counts = get_warehouse_counts(
            monitored_outposts
        )

        if counts is None:

            print("STOCK RECHECK FAILED")

            return

        current_destination = select_destination(
            counts,
            home_outpost_id
        )

        if current_destination is None:

            print("NO REAGENT REQUIRES DELIVERY")

            sleep(POLL_INTERVAL)

            continue

        if current_destination != destination_outpost_id:

            print(
                "DESTINATION CHANGED AFTER RECHECK:",
                destination_outpost_id,
                "->",
                current_destination
            )

            destination_outpost_id = current_destination

            destination_station = biome_stations.get(
                destination_outpost_id
            )

            if destination_station is None:
                return

        selected_reagents = select_destination_reagents(
            counts,
            home_outpost_id,
            destination_outpost_id,
            cargo_pod_count
        )

        if not selected_reagents:

            sleep(POLL_INTERVAL)

            continue

        # --------------------------------------
        # Request and load each reagent.
        # One reagent type per Cargo Pod.
        # --------------------------------------

        for item_id in selected_reagents:

            if is_stalled(drone):

                print(
                    "REAGENT LOADING STOPPED:",
                    drone.status()
                )

                return

            loaded_types = len(
                find_loaded_reagents(drone)
            )

            if loaded_types >= cargo_pod_count:

                print(
                    "ALL CARGO PODS ASSIGNED:",
                    cargo_pod_count
                )

                break

            available_space = get_remaining_cargo_capacity(
                drone,
                item_id
            )

            request_quantity = min(
                REPLENISH_QUANTITY,
                available_space
            )

            if request_quantity <= 0:

                print(
                    "NO CARGO SPACE FOR REAGENT:",
                    item_id
                )

                break

            print(
                "REAGENT LOAD PLAN:",
                item_id,
                "REQUEST:",
                request_quantity,
                "CARGO SPACE:",
                available_space
            )

            loaded = request_and_load_reagent(
                drone,
                home_station,
                item_id,
                request_quantity
            )

            if loaded < 0:

                print(
                    "REAGENT LOAD FAILED - STOPPING:",
                    item_id
                )

                return

            if loaded == 0:

                continue

            print(
                "REAGENT CARGO TOTAL:",
                cargo.total_count(drone),
                "/",
                cargo.capacity(drone)
            )

        # --------------------------------------
        # Deliver all loaded reagents to the
        # selected biome Outpost.
        # --------------------------------------

        loaded_reagents = find_loaded_reagents(drone)

        if not loaded_reagents:

            print("NO REAGENTS LOADED")

            sleep(POLL_INTERVAL)

            continue

        if not deliver_reagents(
            drone,
            destination_outpost_id,
            destination_station
        ):

            print("REAGENT DELIVERY FAILED")

            return

        print(
            "REAGENT DELIVERY COMPLETED:",
            destination_outpost_id,
            "TYPES:",
            len(loaded_reagents)
        )

        # --------------------------------------
        # Recharge before selecting the next
        # destination.
        # --------------------------------------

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
            "BIO REAGENT COURIER CYCLE COMPLETED"
        )


run(self)