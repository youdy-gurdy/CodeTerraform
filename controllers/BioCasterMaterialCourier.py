# ============================================================
# BIO CASTER MATERIAL COURIER v1.0
#
# DESIGN:
# - Receive material requests from Bio Lab through Signal Bus.
# - Source materials from outpost_8, outpost_10, outpost_17.
# - Use the existing Drone Depot supply protocol.
# - Use four 500-unit Cargo Pods.
# - Deliver through the destination Depot unload protocol.
# - Let the Depot Controller transfer materials to Warehouses.
# - Deliver existing cargo before collecting new materials.
# ============================================================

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

from storage.logistics.adapters.common import (
    DRONE_STATION_CAPACITIES,
)


# ============================================================
# CONFIGURATION
# ============================================================

REQUEST_CHANNEL = "bio.caster.material.request"

SOURCE_OUTPOST_IDS = (
    "outpost_8",
    "outpost_10",
    "outpost_17",
)

DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_medium",
    "drone_station_large",
)

SERVICE_STATION_TYPE = "drone_service_station"

CARGO_POD_MODULE_IDS = (
    "cargo_pod_small",
    "cargo_pod_medium",
    "cargo_pod_large",
)

REQUIRED_CARGO_PODS = 4
POD_CAPACITY = 500
MAX_CARGO_TYPES_PER_TRIP = 4
MAX_CARGO_CAPACITY = 2000

THROTTLE = 1.0
POLL_INTERVAL = 5
CHARGE_TARGET = 1.0


# ============================================================
# COMMON
# ============================================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def validate_identifier(value):

    if not isinstance(value, str) or not value:
        return False

    allowed = (
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "0123456789_.:-"
    )

    for character in value:

        if character not in allowed:
            return False

    return True


def validate_materials(materials):

    if not isinstance(materials, dict) or not materials:
        return False

    for item_id, quantity in materials.items():

        if not validate_identifier(item_id):
            return False

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            return False

    return True


# ============================================================
# COMPONENT RESOLUTION
# ============================================================

def resolve_drone_station(outpost):

    if outpost is None:
        return None

    stations = []

    for station_type in DRONE_STATION_TYPES:

        try:
            refs = outpost.buildings(station_type)
        except Exception:
            continue

        for ref in refs:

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


def resolve_service_station(outpost, required=False):

    if outpost is None:
        return None

    try:

        refs = outpost.buildings(
            SERVICE_STATION_TYPE
        )

    except Exception:
        return None

    if len(refs) != 1:

        if required:

            print(
                "INVALID SERVICE STATION COUNT:",
                outpost.id,
                len(refs)
            )

        return None

    station = get_component(refs[0].id)

    if (
        station is None
        or station.type_id != SERVICE_STATION_TYPE
    ):
        return None

    return station


def resolve_source_stations():

    sources = []

    for outpost_id in SOURCE_OUTPOST_IDS:

        outpost = get_component(outpost_id)

        if outpost is None:

            print(
                "SOURCE OUTPOST NOT FOUND:",
                outpost_id
            )

            return None

        station = resolve_drone_station(
            outpost
        )

        if station is None:

            print(
                "SOURCE DEPOT NOT FOUND:",
                outpost_id
            )

            return None

        service_station = resolve_service_station(
            outpost,
            False
        )

        sources.append({
            "outpost_id": outpost_id,
            "station": station,
            "service_station": service_station,
        })

        print(
            "SOURCE DEPOT:",
            outpost_id,
            station.id
        )

    return sources


def resolve_destination(destination_outpost_id):

    outpost = get_component(
        destination_outpost_id
    )

    if outpost is None:

        print(
            "DESTINATION OUTPOST NOT FOUND:",
            destination_outpost_id
        )

        return None, None, None

    station = resolve_drone_station(
        outpost
    )

    if station is None:
        return outpost, None, None

    service_station = resolve_service_station(
        outpost,
        True
    )

    if service_station is None:
        return outpost, None, None

    return (
        outpost,
        station,
        service_station
    )


# ============================================================
# CARGO VALIDATION
# ============================================================

def get_cargo_pod_count(drone):

    count = 0

    for slot in drone.modules():

        if slot.module_id in CARGO_POD_MODULE_IDS:
            count += 1

    return count


def validate_drone_cargo(drone):

    pod_count = get_cargo_pod_count(
        drone
    )

    total_capacity = cargo.capacity(
        drone
    )

    print(
        "CARGO PODS:",
        pod_count
    )

    print(
        "CARGO CAPACITY:",
        total_capacity
    )

    if pod_count != REQUIRED_CARGO_PODS:

        print(
            "INVALID CARGO POD COUNT:",
            pod_count,
            "EXPECTED:",
            REQUIRED_CARGO_PODS
        )

        return False

    if total_capacity < MAX_CARGO_CAPACITY:

        print(
            "INSUFFICIENT CARGO CAPACITY:",
            total_capacity,
            "EXPECTED:",
            MAX_CARGO_CAPACITY
        )

        return False

    # Existing cargo is allowed.
    # It will be delivered to the destination of the next
    # valid Bio Lab material request before new materials
    # are collected.

    existing_count = cargo.total_count(drone)

    if existing_count > 0:

        print(
            "EXISTING CARGO WILL BE DELIVERED:",
            cargo.items(drone)
        )

    return True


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

        if stack.count < 0:
            return None

        total += stack.count

    return total


def wait_for_station_item_empty(
    drone,
    station,
    item_id
):

    drone.set_status(
        "Waiting for Depot storage transfer: " + item_id
    )

    while True:

        if is_stalled(drone):

            print(
                "DEPOT DELIVERY WAIT STOPPED:",
                drone.status()
            )

            return False

        count = get_station_item_count(
            station,
            item_id
        )

        if count == 0:
            return True

        sleep(POLL_INTERVAL)


# ============================================================
# DEPOT SUPPLY REQUEST
# ============================================================

def request_material(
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
            "MATERIAL SUPPLY REQUEST FAILED:",
            item_id,
            request.get("status"),
            request.get("message")
        )

        return 0

    print(
        "MATERIAL SUPPLY REQUESTED:",
        depot_id,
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
                "INVALID MATERIAL SUPPLY RESPONSE:",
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
                "INVALID MATERIAL SUPPLY RESULT:",
                item_id,
                moved
            )

            return 0

        print(
            "MATERIAL SUPPLY RESULT:",
            item_id,
            result.get("status"),
            "MOVED:",
            moved
        )

        return moved


# ============================================================
# LOAD MATERIAL FROM DEPOT
# ============================================================

def load_material(
    drone,
    source_station,
    item_id,
    supplied
):

    if supplied <= 0:
        return 0

    loaded_total = 0

    drone.set_status(
        "Loading material: " + item_id
    )

    while loaded_total < supplied:

        if is_stalled(drone):

            print(
                "MATERIAL LOADING STOPPED:",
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

        available_space = cargo.space_for(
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

        before = cargo.count(
            drone,
            item_id
        )

        cargo.load(
            drone,
            item_id,
            load_amount
        )

        after = cargo.count(
            drone,
            item_id
        )

        loaded = max(
            0,
            after - before
        )

        if loaded > 0:

            loaded_total += loaded

            print(
                "MATERIAL LOAD PROGRESS:",
                item_id,
                loaded_total,
                "/",
                supplied
            )

        else:

            sleep(POLL_INTERVAL)

    print(
        "MATERIAL LOADED:",
        item_id,
        loaded_total
    )

    return loaded_total


# ============================================================
# COLLECT ONE MATERIAL BATCH
# ============================================================

def collect_batch(
    drone,
    source_stations,
    batch_targets
):

    loaded = {
        item_id: 0
        for item_id in batch_targets
    }

    for source in source_stations:

        if is_stalled(drone):
            return loaded, "drone_stalled"

        source_station = source["station"]
        source_outpost_id = source["outpost_id"]

        needs_source = False

        for item_id, target in batch_targets.items():

            if loaded[item_id] < target:
                needs_source = True
                break

        if not needs_source:
            break

        drone.set_status(
            "Traveling to material source: "
            + source_outpost_id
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

            return loaded, "source_travel_failed"

        print(
            "SOURCE STATION ARRIVED:",
            source_station.id
        )

        source_loaded = False

        for item_id, target in batch_targets.items():

            while loaded[item_id] < target:

                if is_stalled(drone):
                    return loaded, "drone_stalled"

                needed = target - loaded[item_id]

                available_space = cargo.space_for(
                    drone,
                    item_id
                )

                if available_space <= 0:
                    break

                station_capacity = DRONE_STATION_CAPACITIES.get(
                    source_station.type_id
                )

                if station_capacity is None:

                    print(
                        "UNSUPPORTED SOURCE DEPOT:",
                        source_station.type_id
                    )

                    return loaded, "unsupported_depot"

                request_quantity = min(
                    needed,
                    available_space,
                    station_capacity
                )

                if request_quantity <= 0:
                    break

                supplied = request_material(
                    drone,
                    source_station.id,
                    item_id,
                    request_quantity
                )

                if supplied <= 0:
                    break

                loaded_amount = load_material(
                    drone,
                    source_station,
                    item_id,
                    supplied
                )

                if loaded_amount != supplied:

                    print(
                        "MATERIAL LOAD INCOMPLETE:",
                        item_id,
                        loaded_amount,
                        "/",
                        supplied
                    )

                    return loaded, "material_load_incomplete"

                loaded[item_id] += loaded_amount
                source_loaded = True

                # A partial Depot supply means this source
                # has no more available stock for this item.
                if supplied < request_quantity:
                    break

        # Recharge at a local service station when available.
        # This is optional at source Outposts.
        source_service = source.get(
            "service_station"
        )

        if source_loaded and source_service is not None:

            if not service.charge_at_station(
                drone,
                source_service,
                THROTTLE,
                CHARGE_TARGET,
                POLL_INTERVAL
            ):

                print(
                    "SOURCE RECHARGE FAILED:",
                    source_outpost_id
                )

                return loaded, "source_recharge_failed"

    return loaded, "ok"


# ============================================================
# UNLOAD TO DESTINATION DEPOT
# ============================================================

def unload_material_batch(
    drone,
    item_id,
    result
):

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

    print(
        "MATERIAL UNLOAD:",
        item_id,
        "MOVED:",
        moved,
        "REMAINING:",
        cargo.count(drone, item_id)
    )

    return moved > 0


def deliver_cargo(
    drone,
    destination_station
):

    delivered = {}

    loaded_items = cargo.items(
        drone
    )

    for item_id in loaded_items:

        delivered[item_id] = 0
        blocked_retries = 0

        while cargo.count(drone, item_id) > 0:

            if is_stalled(drone):

                print(
                    "MATERIAL DELIVERY STOPPED:",
                    drone.status()
                )

                return delivered, False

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

                return delivered, False

            batch_result = {
                "called": False,
                "moved": 0,
            }

            drone.set_status(
                "Waiting for material Depot unload permission"
            )

            permission_result = client.unload_with_permission(
                drone,
                destination_station.id,
                lambda: unload_material_batch(
                    drone,
                    item_id,
                    batch_result
                ),
                POLL_INTERVAL
            )

            if not batch_result["called"]:

                print(
                    "MATERIAL UNLOAD PERMISSION FAILED:",
                    item_id
                )

                return delivered, False

            moved = batch_result["moved"]

            if moved > 0:

                if not permission_result:

                    print(
                        "MATERIAL UNLOAD COMPLETION FAILED:",
                        item_id
                    )

                    return delivered, False

                delivered[item_id] += moved
                blocked_retries = 0

                if not wait_for_station_item_empty(
                    drone,
                    destination_station,
                    item_id
                ):
                    return delivered, False

            else:

                blocked_retries += 1

                if not wait_for_station_item_empty(
                    drone,
                    destination_station,
                    item_id
                ):
                    return delivered, False

                if blocked_retries >= 5:

                    print(
                        "MATERIAL UNLOAD BLOCKED:",
                        item_id
                    )

                    return delivered, False

                sleep(POLL_INTERVAL)

        print(
            "MATERIAL DELIVERY COMPLETED:",
            item_id,
            delivered[item_id]
        )

    return delivered, True


# ============================================================
# MATERIAL REQUEST PROCESSING
# ============================================================

def process_material_request(
    drone,
    command,
    source_stations
):

    request_id = command.get("request_id")
    caster_id = command.get("caster_id")
    destination_outpost_id = command.get(
        "destination_outpost_id"
    )
    materials = command.get("materials")

    if not validate_identifier(request_id):
        return "invalid_request_id", {}

    if not validate_identifier(caster_id):
        return "invalid_caster_id", {}

    if not validate_identifier(destination_outpost_id):
        return "invalid_destination_outpost", {}

    if not validate_materials(materials):
        return "invalid_materials", {}

    destination_outpost, destination_station, destination_service = (
        resolve_destination(destination_outpost_id)
    )

    if (
        destination_outpost is None
        or destination_station is None
        or destination_service is None
    ):

        return "destination_components_unavailable", {}

    print("------------------------------------------")
    print("MATERIAL REQUEST:", request_id)
    print("BIO CASTER:", caster_id)
    print("DESTINATION:", destination_outpost_id)
    print("MATERIALS:", materials)

    # Charge before traveling to the destination Depot.
    if not service.charge_at_station(
        drone,
        destination_service,
        THROTTLE,
        CHARGE_TARGET,
        POLL_INTERVAL
    ):

        return "initial_charge_failed", {}

    delivered_total = {}

    # --------------------------------------------------------
    # RECOVER EXISTING CARGO
    # --------------------------------------------------------

    existing_count = cargo.total_count(
        drone
    )

    if existing_count > 0:

        existing_items = cargo.items(
            drone
        )

        print(
            "DELIVERING EXISTING CARGO:",
            existing_items
        )

        drone.set_status(
            "Delivering existing cargo to Bio Caster destination"
        )

        existing_delivered, delivery_success = deliver_cargo(
            drone,
            destination_station
        )

        if not delivery_success:

            print(
                "EXISTING CARGO DELIVERY FAILED:",
                existing_delivered
            )

            return (
                "existing_cargo_delivery_failed",
                existing_delivered
            )

        for item_id, amount in existing_delivered.items():

            delivered_total[item_id] = (
                delivered_total.get(item_id, 0)
                + amount
            )

        if cargo.total_count(drone) > 0:

            print(
                "EXISTING CARGO REMAINS:",
                cargo.items(drone)
            )

            return (
                "existing_cargo_delivery_incomplete",
                delivered_total
            )

        print(
            "EXISTING CARGO DELIVERY COMPLETED:",
            existing_delivered
        )

    # --------------------------------------------------------
    # COLLECT NEW MATERIALS
    # --------------------------------------------------------

    remaining = dict(materials)

    # Each trip carries at most four material types.
    # Each type is limited to one 500-unit Cargo Pod.
    while True:

        batch_ids = []

        for item_id, quantity in remaining.items():

            if quantity <= 0:
                continue

            if len(batch_ids) >= MAX_CARGO_TYPES_PER_TRIP:
                break

            batch_ids.append(item_id)

        if not batch_ids:
            break

        batch_targets = {}

        for item_id in batch_ids:

            target = min(
                remaining[item_id],
                POD_CAPACITY
            )

            available_space = cargo.space_for(
                drone,
                item_id
            )

            if available_space < target:

                print(
                    "CARGO POD SPACE INSUFFICIENT:",
                    item_id,
                    available_space,
                    "REQUIRED:",
                    target
                )

                return "cargo_pod_capacity_insufficient", delivered_total

            batch_targets[item_id] = target

        loaded, collect_status = collect_batch(
            drone,
            source_stations,
            batch_targets
        )

        loaded_total = sum(
            loaded.values()
        )

        if loaded_total <= 0:

            print(
                "NO MATERIALS COLLECTED:",
                collect_status
            )

            return "material_unavailable", delivered_total

        # Deliver every successfully loaded item before
        # reporting a partial source-stock failure.
        delivered, delivery_success = deliver_cargo(
            drone,
            destination_station
        )

        if not delivery_success:
            return "delivery_failed", delivered_total

        for item_id, amount in delivered.items():

            delivered_total[item_id] = (
                delivered_total.get(item_id, 0)
                + amount
            )

            remaining[item_id] = max(
                0,
                remaining[item_id] - amount
            )

        for item_id, target in batch_targets.items():

            if delivered.get(item_id, 0) < target:

                print(
                    "MATERIAL BATCH INCOMPLETE:",
                    item_id,
                    "DELIVERED:",
                    delivered.get(item_id, 0),
                    "EXPECTED:",
                    target
                )

                return "partial", delivered_total

        if collect_status != "ok":

            print(
                "MATERIAL COLLECTION FAILED:",
                collect_status
            )

            return "partial", delivered_total

    # Recharge after the delivery cycle.
    if not service.charge_at_station(
        drone,
        destination_service,
        THROTTLE,
        CHARGE_TARGET,
        POLL_INTERVAL
    ):

        return "delivered_recharge_failed", delivered_total

    print("------------------------------------------")
    print(
        "MATERIAL REQUEST COMPLETED:",
        request_id,
        delivered_total
    )

    return "completed", delivered_total


# ============================================================
# SIGNAL BUS RESPONSE
# ============================================================

def send_request_result(
    comms,
    command,
    status,
    delivered
):

    reply_channel = command.get(
        "reply_channel"
    )

    if not isinstance(reply_channel, str) or not reply_channel:
        return False

    payload = {
        "type": "material_supply_result",
        "request_id": command.get("request_id"),
        "drone_id": self.id,
        "caster_id": command.get("caster_id"),
        "status": status,
        "delivered": delivered,
    }

    result = comms.send(
        reply_channel,
        payload
    )

    return get_value(result, "status") == "ok"


# ============================================================
# MAIN
# ============================================================

def run(drone):

    print("=== BIO CASTER MATERIAL COURIER v1.0 ===")
    print("DRONE:", drone.id)
    print("SOURCE OUTPOSTS:", SOURCE_OUTPOST_IDS)
    print("CARGO PODS REQUIRED:", REQUIRED_CARGO_PODS)
    print("POD CAPACITY:", POD_CAPACITY)
    print("MAX CARGO:", MAX_CARGO_CAPACITY)

    if not validate_drone_cargo(drone):

        drone.set_status(
            "Invalid Cargo Pod configuration"
        )

        return

    comms = get_component("comms")

    if comms is None:

        drone.set_status(
            "Signal Bus unavailable"
        )

        return

    source_stations = resolve_source_stations()

    if source_stations is None:

        drone.set_status(
            "Source Depot unavailable"
        )

        return

    print(
        "REQUEST CHANNEL:",
        REQUEST_CHANNEL
    )

    processed_requests = {}

    while True:

        if is_stalled(drone):

            print(
                "COURIER STOPPED:",
                drone.status()
            )

            return

        received = comms.receive(
            REQUEST_CHANNEL
        )

        if received is None:

            if cargo.total_count(drone) > 0:

                drone.set_status(
                    "Holding existing cargo until destination request"
                )

            else:

                drone.set_status(
                    "Waiting for Bio Caster material request"
                )

            sleep(POLL_INTERVAL)
            continue

        packet = get_value(
            received,
            "packet"
        )

        if packet is None:
            continue

        command = get_value(
            packet,
            "value"
        )

        if not isinstance(command, dict):
            continue

        if command.get("type") != "material_supply_request":
            continue

        request_id = command.get("request_id")

        if not validate_identifier(request_id):
            print("INVALID MATERIAL REQUEST ID")
            continue

        # Ignore a duplicate request already completed.
        if request_id in processed_requests:

            previous = processed_requests[request_id]

            send_request_result(
                comms,
                command,
                previous["status"],
                previous["delivered"]
            )

            continue

        drone.set_status(
            "Processing Bio Caster material request"
        )

        status, delivered = process_material_request(
            drone,
            command,
            source_stations
        )

        send_request_result(
            comms,
            command,
            status,
            delivered
        )

        print(
            "MATERIAL COURIER RESULT:",
            request_id,
            status,
            delivered
        )

        if status == "completed":

            processed_requests[request_id] = {
                "status": status,
                "delivered": delivered,
            }

        drone.set_status(
            "Waiting for Bio Caster material request"
        )


run(self)