# ==========================================
# URANIUM COLLECTION v1.1
#
# COLLECT URANIUM FROM WEATHER EVENTS
# DELIVER URANIUM TO LEAD CASK
# ==========================================

from storage.logistics.transfer import execute_drone_cargo_transfer_auto

from transport.drone import navigation
from transport.drone import cargo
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

# Residue lifetime is 48 game hours after storm dissipation.
URANIUM_RESIDUE_LIFETIME = 48.0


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
    skipped_event_ids
):

    state = notebook.get(
        weather_state_key,
        None
    )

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

        # Weather Event IDs come from the packet stream
        # (for example: storm_1613), not a fixed storm_dust_ prefix.
        if event_id in skipped_event_ids:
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

        dissipates_at = event.get(
            "storm_dissipates_at_gh"
        )

        # Never dispatch before a station has observed this storm.
        if (
            not isinstance(dissipates_at, (int, float))
            or isinstance(dissipates_at, bool)
        ):
            continue

        if now_game_hour < dissipates_at:
            continue

        residue_deadline = (
            dissipates_at + URANIUM_RESIDUE_LIFETIME
        )

        remaining_hours = residue_deadline - now_game_hour

        if remaining_hours <= 0:

            print(
                "EVENT RESIDUE WINDOW PASSED:",
                event_id
            )

            mark_weather_event_expired(
                notebook,
                weather_state_key,
                event_id
            )

            continue

        ready.append({
            "event_id": event_id,
            "x": x,
            "y": y,
            "storm_dissipates_at_gh": dissipates_at,
            "remaining_hours": remaining_hours,
        })

    # Prioritize the event with the shortest estimated residue window.
    ready.sort(
        key=lambda event: event["remaining_hours"]
    )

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
        "Waiting for uranium collector refueling"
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
        "Flying to uranium deposit"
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


def deliver_cargo(drone, drone_station):

    items = get_cargo_items(drone)

    if not items:
        return True

    if items != ["raw_uranium"]:
        print(
            "UNEXPECTED DRONE CARGO:",
            items
        )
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

    drone.set_status(
        "Delivering uranium directly to Lead Cask"
    )

    while True:

        items = get_cargo_items(drone)

        if not items:
            print("LEAD CASK DELIVERY COMPLETED")
            return True

        if items != ["raw_uranium"]:
            print(
                "UNEXPECTED DRONE CARGO:",
                items
            )
            return False

        before = get_cargo_count(
            drone,
            "raw_uranium"
        )

        if (
            not isinstance(before, int)
            or isinstance(before, bool)
            or before <= 0
        ):
            print(
                "INVALID URANIUM CARGO COUNT:",
                before
            )
            return False

        result = execute_drone_cargo_transfer_auto(
            drone.id,
            "raw_uranium",
            before,
            None
        )

        if not get_value(result, "success", False):
            print(
                "LEAD CASK DELIVERY FAILED:",
                get_value(result, "status"),
                get_value(result, "message")
            )
            return False

        moved = get_value(result, "moved", 0)

        after = get_cargo_count(
            drone,
            "raw_uranium"
        )

        if (
            moved != get_value(result, "allocated")
            or before - after != moved
            or after >= before
        ):
            print(
                "LEAD CASK DELIVERY VERIFICATION FAILED:",
                "before=", before,
                "moved=", moved,
                "after=", after
            )
            return False


# ==========================================
# COLLECTION
# ==========================================

def collect_at_coordinate(drone):

    collected = False

    while True:

        if is_stalled(drone):
            return "error"

        result = drone.collect()

        status = get_value(
            result,
            "status"
        )

        if status == "ok":

            item_id = get_value(
                result,
                "item_id"
            )

            amount = get_value(
                result,
                "collected",
                0
            )

            print(
                "RESIDUE COLLECTED:",
                item_id,
                amount
            )

            if (
                item_id == "raw_uranium"
                and isinstance(amount, (int, float))
                and amount > 0
            ):
                collected = True

            continue

        if status == "nothing_here":

            if collected:
                return "complete"

            return "empty"

        if status == "no_cargo_space":
            return "full"

        if status in ("moving", "busy"):

            sleep(POLL_INTERVAL)
            continue

        print(
            "WEATHER COLLECTION FAILED:",
            status
        )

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
    x = event["x"]
    y = event["y"]

    collected_any = (
        get_cargo_count(drone, "raw_uranium") > 0
    )

    print(
        "STARTING URANIUM EVENT:",
        event_id,
        "COORDINATE:",
        x,
        y
    )

    if not return_to_service(
        drone,
        service_station
    ):
        return False

    if not travel_to_coordinate(
        drone,
        x,
        y
    ):
        return False

    while True:

        result = collect_at_coordinate(drone)

        if result == "error":
            return False

        if result == "empty":

            if not collected_any:

                print(
                    "EVENT CURRENTLY EMPTY:",
                    event_id
                )

                # nothing_here does not distinguish a wrong coordinate,
                # an ungenerated deposit, or an exhausted deposit.
                # Keep the event ready for a later patrol.
                return "empty"

            break

        if result == "complete":

            collected_any = True
            break

        if result == "full":

            if get_cargo_count(
                drone,
                "raw_uranium"
            ) <= 0:
                print("CARGO FULL WITHOUT RAW URANIUM")
                return False

            collected_any = True

            if not return_to_service(
                drone,
                service_station
            ):
                return False

            if not deliver_cargo(
                drone,
                drone_station
            ):
                return False

            if not return_to_service(
                drone,
                service_station
            ):
                return False

            if not travel_to_coordinate(
                drone,
                x,
                y
            ):
                return False

    if not return_to_service(
        drone,
        service_station
    ):
        return False

    if not deliver_cargo(
        drone,
        drone_station
    ):
        return False

    if get_cargo_items(drone):
        print(
            "CARGO REMAINS AFTER DELIVERY:",
            get_cargo_items(drone)
        )
        return False

    if not mark_weather_event_recovered(
        notebook,
        weather_state_key,
        event_id
    ):
        return False

    print(
        "WEATHER EVENT RECOVERED:",
        event_id
    )

    return True


# ==========================================
# MAIN
# ==========================================

def run(
    drone,
    outpost_id,
    weather_state_key
):

    print("=== URANIUM COLLECTOR v1.1 ===")
    print("OUTPOST:", outpost_id)

    if not drone.is_plated():

        print("ERROR: SHIELDED ARMOR REQUIRED")

        drone.set_status(
            "Uranium collection requires shield plating",
            "error"
        )

        return

    print("SHIELDED ARMOR: OK")
    print("DRONE:", drone.id)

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

    drone_station, service_station = resolve_components(
        outpost_id
    )

    if drone_station is None:
        print("COMPONENT RESOLUTION FAILED")
        return

    # Deliver radioactive cargo left aboard after restart.
    if get_cargo_items(drone):

        if not return_to_service(
            drone,
            service_station
        ):
            return

        if not deliver_cargo(
            drone,
            drone_station
        ):
            return

    skipped_event_ids = set()

    while True:

        now_game_hour = clock.elapsed_game_hours()

        events = get_ready_events(
            notebook,
            weather_state_key,
            now_game_hour,
            skipped_event_ids
        )

        if not events:

            if skipped_event_ids:
                skipped_event_ids.clear()

            drone.set_status(
                "Waiting for uranium weather events"
            )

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

            print(
                "URANIUM COLLECTION ERROR:",
                event["event_id"]
            )

            drone.set_status(
                "Uranium collection stopped by error",
                "error"
            )

            return

        print(
            "URANIUM EVENT CYCLE COMPLETED:",
            event["event_id"]
        )
