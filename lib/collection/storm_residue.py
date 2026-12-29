# ==========================================
# STORM RESIDUE COLLECTION v1.0
#
# COLLECT STORM RESIDUES FROM WEATHER EVENTS
# ==========================================

from storage.logistics.transfer import execute_drone_cargo_transfer_auto

from transport.drone import navigation
from transport.drone import cargo
from transport.drone import client
from transport.drone.status import is_stalled as drone_is_stalled


DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
)

THROTTLE = 1.0
REFUEL_TARGET = 1.0

POLL_INTERVAL = 5
ARCHIVE_RETRY_INTERVAL = 1

COORDINATE_ARRIVAL_TOLERANCE = 2.0

RESIDUE_CONFIG = {
    "dust": {
        "item_id": "raw_uranium",
        "lifetime": 48.0,
    },
    "thunderstorm": {
        "item_id": "storm_glass",
        "lifetime": 96.0,
    },
}

SUPPORTED_RESIDUE_ITEMS = (
    "raw_uranium",
    "storm_glass",
)


# ==========================================
# VALUE ACCESS
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


# ==========================================
# DRONE STATUS
# ==========================================

def is_stalled(drone):

    status = drone.status()

    if status in (
        "scrambled",
        "stalled_no_oil",
        "stalled_no_route",
        "being_rescued",
        "waiting_service",
    ):
        print("DRONE STOPPED:", status)
        return True

    return drone_is_stalled(drone)


# ==========================================
# WEATHER ARCHIVE STATUS
# ==========================================

def update_weather_event_status(
    notebook,
    weather_state_key,
    event_id,
    target_status
):

    def updater(state):

        if not isinstance(state, dict):
            return state

        events = state.get("events")

        if not isinstance(events, dict):
            return state

        event = events.get(event_id)

        if not isinstance(event, dict):
            return state

        if event.get("status") == "ready":
            event["status"] = target_status

        return state

    while True:

        result = notebook.transaction(
            weather_state_key,
            {
                "events": {},
                "storm_observations": {},
            },
            updater
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            print(
                "WEATHER ARCHIVE UPDATE FAILED:",
                event_id,
                status
            )
            return False

        break

    state = notebook.get(
        weather_state_key,
        None
    )

    if not isinstance(state, dict):
        return False

    events = state.get("events")

    if not isinstance(events, dict):
        return False

    event = events.get(event_id)

    return (
        isinstance(event, dict)
        and event.get("status") == target_status
    )


def mark_weather_event_recovered(
    notebook,
    weather_state_key,
    event_id
):

    return update_weather_event_status(
        notebook,
        weather_state_key,
        event_id,
        "recovered"
    )


def mark_weather_event_expired(
    notebook,
    weather_state_key,
    event_id
):

    return update_weather_event_status(
        notebook,
        weather_state_key,
        event_id,
        "expired"
    )


# ==========================================
# WEATHER ARCHIVE
# ==========================================

def get_ready_events(
    notebook,
    weather_state_key,
    now_game_hour,
    skipped_event_ids,
    shielded
):

    state = notebook.get(weather_state_key, None)

    if not isinstance(state, dict):
        return []

    events = state.get("events")

    if not isinstance(events, dict):
        return []

    ready = []

    for event_id, event in events.items():

        if not isinstance(event, dict):
            continue

        if event.get("status") != "ready":
            continue

        if event_id in skipped_event_ids:
            continue

        storm_kind = event.get("storm_kind")
        residue = RESIDUE_CONFIG.get(storm_kind)

        if residue is None:
            continue

        if storm_kind == "dust" and not shielded:
            continue

        coordinate = event.get("coordinate")

        if not isinstance(coordinate, dict):
            continue

        x = coordinate.get("x")
        y = coordinate.get("y")

        if (
            not isinstance(x, (int, float))
            or isinstance(x, bool)
            or not isinstance(y, (int, float))
            or isinstance(y, bool)
        ):
            continue

        dissipates_at = event.get("storm_dissipates_at_gh")

        if (
            not isinstance(dissipates_at, (int, float))
            or isinstance(dissipates_at, bool)
        ):
            continue

        if now_game_hour < dissipates_at:
            continue

        remaining_hours = (
            dissipates_at + residue["lifetime"] - now_game_hour
        )

        if remaining_hours <= 0:

            print("EVENT RESIDUE WINDOW PASSED:", event_id)

            mark_weather_event_expired(
                notebook,
                weather_state_key,
                event_id
            )

            continue

        ready.append({
            "event_id": event_id,
            "storm_kind": storm_kind,
            "item_id": residue["item_id"],
            "x": x,
            "y": y,
            "storm_dissipates_at_gh": dissipates_at,
            "remaining_hours": remaining_hours,
        })

    ready.sort(key=lambda event: event["remaining_hours"])

    return ready


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_components(outpost_id):

    outpost = get_component(outpost_id)

    if outpost is None:
        print("OUTPOST NOT FOUND:", outpost_id)
        return None, None

    station_refs = []

    for station_type in DRONE_STATION_TYPES:

        for ref in outpost.buildings(station_type):
            station_refs.append(ref)

    if len(station_refs) != 1:

        print(
            "INVALID DRONE STATION COUNT:",
            len(station_refs)
        )

        for ref in station_refs:
            print("FOUND DRONE STATION:", ref.id)

        return None, None

    drone_station = get_component(
        station_refs[0].id
    )

    if drone_station is None:
        print(
            "DRONE STATION COMPONENT NOT FOUND:",
            station_refs[0].id
        )
        return None, None

    if drone_station.type_id not in DRONE_STATION_TYPES:
        print(
            "INVALID DRONE STATION TYPE:",
            drone_station.type_id
        )
        return None, None

    service_refs = outpost.buildings(
        "drone_service_station"
    )

    if len(service_refs) != 1:

        print(
            "INVALID SERVICE STATION COUNT:",
            len(service_refs)
        )

        return None, None

    service_station = get_component(
        service_refs[0].id
    )

    if (
        service_station is None
        or service_station.type_id != "drone_service_station"
    ):
        print("SERVICE STATION INVALID")
        return None, None

    print("DRONE STATION:", drone_station.id)
    print("SERVICE STATION:", service_station.id)

    return drone_station, service_station


# ==========================================
# REFUEL
# ==========================================

def wait_for_refuel(drone):

    drone.set_status(
        "Waiting for storm residue collector refueling"
    )

    while True:

        if is_stalled(drone):
            return False

        oil_percent = drone.oil_tank.percent()

        if oil_percent >= REFUEL_TARGET:

            print(
                "REFUEL COMPLETE:",
                oil_percent
            )

            return True

        sleep(POLL_INTERVAL)


def return_to_service(drone, service_station):

    if drone.current_station() == service_station.id:
        return wait_for_refuel(drone)

    drone.set_status(
        "Returning to Drone Service Station"
    )

    if not navigation.travel_to_station(
        drone,
        service_station.id,
        THROTTLE,
        POLL_INTERVAL
    ):
        print(
            "SERVICE RETURN FAILED:",
            drone.status()
        )
        return False

    print(
        "SERVICE STATION ARRIVED:",
        service_station.id
    )

    return wait_for_refuel(drone)


# ==========================================
# TRAVEL
# ==========================================

def travel_to_coordinate(drone, x, y):

    if (
        drone.current_station() == ""
        and drone.get_distance_to(x, y)
        <= COORDINATE_ARRIVAL_TOLERANCE
    ):
        return True

    if not navigation.undock(
        drone,
        POLL_INTERVAL
    ):
        print("UNDOCK FAILED")
        return False

    drone.set_status(
        "Flying to storm residue deposit"
    )

    if not navigation.travel_to_coordinates(
        drone,
        x,
        y,
        THROTTLE,
        COORDINATE_ARRIVAL_TOLERANCE,
        POLL_INTERVAL
    ):
        print(
            "WEATHER COORDINATE FLIGHT FAILED:",
            x,
            y,
            drone.status()
        )
        return False

    print(
        "WEATHER COORDINATE REACHED:",
        x,
        y
    )

    return True


# ==========================================
# CARGO
# ==========================================

def get_cargo_items(drone):

    contents = cargo.contents(drone)

    if not isinstance(contents, dict):
        return []

    items = []

    for item_id, amount in contents.items():

        if (
            isinstance(amount, (int, float))
            and amount > 0
        ):
            items.append(item_id)

    return items


def get_cargo_count(drone, item_id):

    return cargo.count(
        drone,
        item_id
    )


def unload_residue(drone, item_id):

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
                "RESIDUE UNLOAD MADE NO PROGRESS:",
                item_id,
                "REMAINING:",
                after
            )

            return False


def deliver_cargo(drone, drone_station):

    items = get_cargo_items(drone)

    if not items:
        return True

    for item_id in items:

        if item_id not in SUPPORTED_RESIDUE_ITEMS:
            print("UNEXPECTED DRONE CARGO:", items)
            return False

    while True:

        items = get_cargo_items(drone)

        if not items:
            print("RESIDUE DELIVERY COMPLETED")
            return True

        for item_id in items:

            if item_id not in SUPPORTED_RESIDUE_ITEMS:
                print("UNEXPECTED DRONE CARGO:", items)
                return False

            if not navigation.travel_to_station(
                drone,
                drone_station.id,
                THROTTLE,
                POLL_INTERVAL
            ):
                print(
                    "DRONE STATION TRAVEL FAILED:",
                    drone.status()
                )
                return False

            if drone.current_station() != drone_station.id:
                print("DRONE STATION DOCKING NOT CONFIRMED")
                return False

            before = get_cargo_count(
                drone,
                item_id
            )

            if (
                not isinstance(before, int)
                or isinstance(before, bool)
                or before <= 0
            ):
                print(
                    "INVALID RESIDUE CARGO COUNT:",
                    item_id,
                    before
                )
                return False

            if item_id == "storm_glass":

                drone.set_status(
                    "Waiting for Depot unload permission"
                )

                if not client.unload_with_permission(
                    drone,
                    drone_station.id,
                    lambda: unload_residue(
                        drone,
                        item_id
                    ),
                    POLL_INTERVAL
                ):
                    print(
                        "DEPOT DELIVERY FAILED:",
                        item_id
                    )
                    return False

                print(
                    "DEPOT DELIVERY COMPLETED:",
                    item_id,
                    before
                )

                continue

            drone.set_status(
                "Delivering " + item_id + " through Storage Manager"
            )

            result = execute_drone_cargo_transfer_auto(
                drone.id,
                item_id,
                before,
                None
            )

            if not get_value(result, "success", False):
                print(
                    "RESIDUE DELIVERY FAILED:",
                    item_id,
                    get_value(result, "status"),
                    get_value(result, "message")
                )
                return False

            moved = get_value(result, "moved", 0)
            after = get_cargo_count(
                drone,
                item_id
            )

            if (
                moved != get_value(result, "allocated")
                or before - after != moved
                or after >= before
            ):
                print(
                    "RESIDUE DELIVERY VERIFICATION FAILED:",
                    item_id,
                    "before=", before,
                    "moved=", moved,
                    "after=", after
                )
                return False


# ==========================================
# COLLECTION
# ==========================================

def collect_at_coordinate(drone, expected_item_id):

    collected = False

    while True:

        if is_stalled(drone):
            return "error"

        result = drone.collect()
        status = get_value(result, "status")

        if status == "ok":

            item_id = get_value(result, "item_id")
            amount = get_value(result, "collected", 0)

            print("RESIDUE COLLECTED:", item_id, amount)

            if item_id != expected_item_id:
                print(
                    "UNEXPECTED RESIDUE TYPE:",
                    "expected=", expected_item_id,
                    "received=", item_id
                )
                return "error"

            if (
                isinstance(amount, (int, float))
                and not isinstance(amount, bool)
                and amount > 0
            ):
                collected = True

            continue

        if status == "nothing_here":
            return "complete" if collected else "empty"

        if status == "no_cargo_space":
            return "full"

        if status in ("moving", "busy"):
            sleep(POLL_INTERVAL)
            continue

        print("WEATHER COLLECTION FAILED:", status)
        return "error"


# ==========================================
# PROCESS ONE EVENT
# ==========================================

def process_event(
    drone,
    event,
    drone_station,
    service_station,
    notebook,
    weather_state_key
):

    event_id = event["event_id"]
    item_id = event["item_id"]
    x = event["x"]
    y = event["y"]

    collected_this_event = False

    print(
        "STARTING RESIDUE EVENT:",
        event_id,
        event["storm_kind"],
        item_id,
        "COORDINATE:",
        x,
        y
    )

    if not return_to_service(drone, service_station):
        return False

    if not travel_to_coordinate(drone, x, y):
        return False

    while True:

        result = collect_at_coordinate(drone, item_id)

        if result == "error":
            return False

        if result == "empty":

            if not collected_this_event:
                print("EVENT CURRENTLY EMPTY:", event_id)
                return "empty"

            break

        if result == "complete":
            collected_this_event = True
            break

        if result == "full":

            if get_cargo_count(drone, item_id) <= 0:
                print("CARGO FULL WITHOUT EXPECTED RESIDUE:", item_id)
                return False

            collected_this_event = True

            if not return_to_service(drone, service_station):
                return False

            if not deliver_cargo(drone, drone_station):
                return False

            if not return_to_service(drone, service_station):
                return False

            if not travel_to_coordinate(drone, x, y):
                return False

    if not return_to_service(drone, service_station):
        return False

    if not deliver_cargo(drone, drone_station):
        return False

    if get_cargo_items(drone):
        print("CARGO REMAINS AFTER DELIVERY:", get_cargo_items(drone))
        return False

    if not mark_weather_event_recovered(
        notebook,
        weather_state_key,
        event_id
    ):
        return False

    print("WEATHER EVENT RECOVERED:", event_id)

    return True


# ==========================================
# MAIN
# ==========================================

def run(
    drone,
    outpost_id,
    weather_state_key
):

    print("=== STORM RESIDUE COLLECTOR v1.0 ===")
    print("OUTPOST:", outpost_id)
    print("DRONE:", drone.id)

    shielded = drone.is_plated()

    if shielded:
        print("SHIELDED ARMOR: OK")
    else:
        print("SHIELDED ARMOR: NOT INSTALLED; DUST EVENTS SKIPPED")

    print(
        "OIL:",
        drone.oil_tank.level(),
        "/",
        drone.oil_tank.capacity()
    )

    notebook = get_component("notebook")

    if notebook is None:
        raise RuntimeError("Data Archive unavailable")

    clock = get_component("clock")

    if clock is None:
        raise RuntimeError("Game clock unavailable")

    drone_station, service_station = resolve_components(outpost_id)

    if drone_station is None:
        print("COMPONENT RESOLUTION FAILED")
        return

    if get_cargo_items(drone):

        if not return_to_service(drone, service_station):
            return

        if not deliver_cargo(drone, drone_station):
            return

    skipped_event_ids = set()

    while True:

        now_game_hour = clock.elapsed_game_hours()

        events = get_ready_events(
            notebook,
            weather_state_key,
            now_game_hour,
            skipped_event_ids,
            shielded
        )

        if not events:

            if skipped_event_ids:
                skipped_event_ids.clear()

            drone.set_status("Waiting for storm residue events")
            sleep(POLL_INTERVAL)
            continue

        event = events[0]

        result = process_event(
            drone,
            event,
            drone_station,
            service_station,
            notebook,
            weather_state_key
        )

        if result == "empty":
            skipped_event_ids.add(event["event_id"])
            continue

        if result is False:

            print("STORM RESIDUE COLLECTION ERROR:", event["event_id"])

            drone.set_status(
                "Storm residue collection stopped by error",
                "error"
            )

            return

        print("STORM RESIDUE EVENT COMPLETED:", event["event_id"])