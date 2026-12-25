
# ==========================================
# URANIUM COLLECTOR v1.0
#
# DESIGN:
# - Read completed weather events from Data Archive.
# - Fly to reconstructed deposit coordinates.
# - Collect weather residue using self.collect().
# - Refuel at Drone Service Station.
# - Deliver cargo through Depot unload permission.
# - Let Storage Manager route raw uranium to Lead Cask.
# - Persist completed event IDs across restarts.
# ==========================================


# ==========================================
# CONFIGURATION
# ==========================================

OUTPOST_ID = "outpost_18"

WEATHER_STATE_KEY = "weather.uranium.events"
COLLECTOR_STATE_KEY = "uranium.collector.events"

DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
)

THROTTLE = 1.0
REFUEL_TARGET = 1.0

POLL_INTERVAL = 5
ARCHIVE_RETRY_INTERVAL = 1


# ==========================================
# COMPONENTS
# ==========================================

notebook = get_component("notebook")

if notebook is None:
    raise RuntimeError("Data Archive unavailable")


from transport.drone import client
from transport.drone.status import is_stalled as drone_is_stalled


# ==========================================
# VALUE ACCESS
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


# ==========================================
# COLLECTOR STATE
# ==========================================

def create_initial_state():

    return {
        "version": 1,
        "completed": {},
    }


def validate_collector_state(state):

    if not isinstance(state, dict):
        return False

    if state.get("version") != 1:
        return False

    if not isinstance(state.get("completed"), dict):
        return False

    return True


def initialize_collector_state():

    state = notebook.get(
        COLLECTOR_STATE_KEY,
        None
    )

    if state is None:

        def updater(current):
            return create_initial_state()

        while True:

            result = notebook.transaction(
                COLLECTOR_STATE_KEY,
                create_initial_state(),
                updater
            )

            status = get_value(
                result,
                "status"
            )

            if status == "busy":
                sleep(ARCHIVE_RETRY_INTERVAL)
                continue

            if status != "ok":
                raise RuntimeError(
                    "Collector state initialization failed: "
                    + str(status)
                )

            break

        state = notebook.get(
            COLLECTOR_STATE_KEY,
            None
        )

    if not validate_collector_state(state):
        raise RuntimeError(
            "Invalid Uranium Collector state"
        )

    return state


def is_event_completed(event_id):

    state = notebook.get(
        COLLECTOR_STATE_KEY,
        None
    )

    if not validate_collector_state(state):
        return False

    return bool(
        state["completed"].get(event_id, False)
    )


def mark_event_completed(event_id):

    def updater(state):

        if not validate_collector_state(state):
            return state

        state["completed"][event_id] = True

        return state

    while True:

        result = notebook.transaction(
            COLLECTOR_STATE_KEY,
            create_initial_state(),
            updater
        )

        status = get_value(
            result,
            "status"
        )

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            raise RuntimeError(
                "Collector event update failed: "
                + str(status)
            )

        break


# ==========================================
# WEATHER ARCHIVE
# ==========================================

def get_ready_events(skipped_event_ids=None):

    if skipped_event_ids is None:
        skipped_event_ids = set()

    state = notebook.get(
        WEATHER_STATE_KEY,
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

        # Only dust storms are uranium collection targets.
        if not event_id.startswith("storm_dust_"):
            continue

        if event.get("status") != "ready":
            continue

        if event_id in skipped_event_ids:
            continue

        coordinate = event.get("coordinate")

        if not isinstance(coordinate, dict):
            continue

        x = coordinate.get("x")
        y = coordinate.get("y")

        if not isinstance(x, (int, float)):
            continue

        if not isinstance(y, (int, float)):
            continue

        if is_event_completed(event_id):
            continue

        ready.append({
            "event_id": event_id,
            "x": x,
            "y": y,
        })

    return ready


# ==========================================
# DRONE STATUS
# ==========================================

def is_stalled():

    status = self.status()

    if status in (
        "scrambled",
        "stalled_no_oil",
        "stalled_no_route",
        "being_rescued",
        "waiting_service",
    ):
        print("DRONE STOPPED:", status)
        return True

    return drone_is_stalled(self)


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_components():

    outpost = get_component(OUTPOST_ID)

    if outpost is None:
        print("OUTPOST NOT FOUND:", OUTPOST_ID)
        return None, None

    # --------------------------------------
    # Drone Service Station
    # --------------------------------------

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

    # --------------------------------------
    # Drone Station
    # --------------------------------------

    station_refs = []

    for station_type in DRONE_STATION_TYPES:

        station_refs.extend(
            outpost.buildings(station_type)
        )

    if len(station_refs) != 1:

        print(
            "INVALID DRONE STATION COUNT:",
            len(station_refs)
        )

        return None, None

    depot_station = get_component(
        station_refs[0].id
    )

    if (
        depot_station is None
        or depot_station.type_id not in DRONE_STATION_TYPES
    ):
        print("DRONE STATION INVALID")
        return None, None

    return service_station, depot_station


# ==========================================
# WAIT FOR STATION
# ==========================================

def wait_for_station(station_id):

    while self.current_station() != station_id:

        if is_stalled():
            return False

        sleep(POLL_INTERVAL)

    return True


# ==========================================
# REFUEL
# ==========================================

def wait_for_refuel():

    self.set_status(
        "Waiting for uranium collector refueling"
    )

    while True:

        if is_stalled():
            return False

        oil_percent = self.oil_tank.percent()

        if oil_percent >= REFUEL_TARGET:

            print(
                "REFUEL COMPLETE:",
                oil_percent
            )

            return True

        sleep(POLL_INTERVAL)


def return_to_service(service_station):

    if self.current_station() == service_station.id:
        return wait_for_refuel()

    self.set_status(
        "Returning to Drone Service Station"
    )

    action = self.go_to_station(
        service_station.id
    )

    if action.status != "ok":

        print(
            "SERVICE RETURN FAILED:",
            action.status,
            action.message
        )

        return False

    result = self.set_throttle(
        THROTTLE
    )

    if result.status != "ok":
        print("SERVICE RETURN THROTTLE FAILED")
        return False

    if not wait_for_station(service_station.id):
        return False

    print(
        "SERVICE STATION ARRIVED:",
        service_station.id
    )

    return wait_for_refuel()


# ==========================================
# TRAVEL TO WEATHER COORDINATE
# ==========================================

def travel_to_coordinate(x, y):

    position = self.position()

    if (
        self.current_station() == ""
        and self.get_distance_to(x, y) <= 2
    ):
        return True

    if self.current_station() != "":

        result = self.undock()

        if result.status != "ok":
            print("UNDOCK FAILED:", result.status)
            return False

        while self.current_station() != "":

            if is_stalled():
                return False

            sleep(POLL_INTERVAL)

    action = self.go_to(
        x,
        y
    )

    if action.status != "ok":

        print(
            "WEATHER COORDINATE FLIGHT FAILED:",
            action.status,
            action.message
        )

        return False

    result = self.set_throttle(
        THROTTLE
    )

    if result.status != "ok":
        print("FLIGHT THROTTLE FAILED")
        return False

    self.set_status(
        "Flying to uranium deposit"
    )

    while self.get_distance_to(x, y) > 2:

        if is_stalled():
            return False

        sleep(POLL_INTERVAL)

    print(
        "WEATHER COORDINATE REACHED:",
        x,
        y
    )

    return True


# ==========================================
# CARGO
# ==========================================

def get_cargo_items():

    contents = self.cargo.contents()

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


def get_cargo_count(item_id):

    contents = self.cargo.contents()

    if not isinstance(contents, dict):
        return 0

    return contents.get(item_id, 0)


def unload_all_cargo():

    while True:

        items = get_cargo_items()

        if not items:
            return True

        made_progress = False

        for item_id in items:

            before = get_cargo_count(item_id)

            if before <= 0:
                continue

            self.cargo.unload(
                item_id,
                before
            )

            after = get_cargo_count(item_id)

            if after < before:
                made_progress = True

            if after > 0 and after >= before:

                print(
                    "CARGO UNLOAD MADE NO PROGRESS:",
                    item_id,
                    after
                )

                return False

        if not made_progress:
            return False


# ==========================================
# DEPOT DELIVERY
# ==========================================

def deliver_cargo(depot_station):

    if not get_cargo_items():
        return True

    if self.current_station() != depot_station.id:

        action = self.go_to_station(
            depot_station.id
        )

        if action.status != "ok":

            print(
                "DEPOT TRAVEL FAILED:",
                action.status,
                action.message
            )

            return False

        result = self.set_throttle(
            THROTTLE
        )

        if result.status != "ok":
            print("DEPOT TRAVEL THROTTLE FAILED")
            return False

        if not wait_for_station(depot_station.id):
            return False

    print(
        "DEPOT ARRIVED:",
        depot_station.id
    )

    self.set_status(
        "Waiting for radioactive cargo unload permission"
    )

    if not client.unload_with_permission(
        self,
        depot_station.id,
        unload_all_cargo,
        POLL_INTERVAL
    ):

        print("DEPOT CARGO DELIVERY FAILED")
        return False

    print("DEPOT CARGO DELIVERY COMPLETED")

    return True


# ==========================================
# COLLECT WEATHER RESIDUE
# ==========================================

def collect_at_coordinate():

    collected_raw_uranium = 0

    while True:

        if is_stalled():
            return "error"

        result = self.collect()

        status = get_value(
            result,
            "status"
        )

        if status == "ok":

            item_id = get_value(
                result,
                "item_id"
            )

            collected = get_value(
                result,
                "collected",
                0
            )

            print(
                "WEATHER RESIDUE COLLECTED:",
                item_id,
                collected
            )

            # Count only raw uranium.
            if (
                item_id == "raw_uranium"
                and isinstance(collected, (int, float))
                and collected > 0
            ):
                collected_raw_uranium += collected

            continue

        if status == "nothing_here":

            if collected_raw_uranium > 0:

                print(
                    "RAW URANIUM COLLECTION COMPLETE:",
                    collected_raw_uranium
                )

                return "complete"

            print(
                "NO RAW URANIUM COLLECTED AT COORDINATE"
            )

            return "empty"

        if status == "no_cargo_space":

            print("CARGO FULL AT WEATHER COORDINATE")
            return "full"

        if status in (
            "moving",
            "busy",
        ):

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
    event,
    service_station,
    depot_station
):

    event_id = event["event_id"]
    x = event["x"]
    y = event["y"]

    print(
        "STARTING URANIUM EVENT:",
        event_id,
        "COORDINATE:",
        x,
        y
    )

    # Ensure full fuel before flight.
    if not return_to_service(service_station):
        return False

    if not travel_to_coordinate(x, y):
        return False

    while True:

        result = collect_at_coordinate()

        if result == "error":
            return False

        # No uranium was collected.
        # Keep the event pending and let the main
        # loop try other events before retrying it.
        if result == "empty":

            print(
                "EVENT LEFT PENDING:",
                event_id
            )

            return "empty"

        # Mark complete only after raw uranium
        # was collected and the coordinate is empty.
        if result == "complete":

            mark_event_completed(event_id)

            print(
                "WEATHER EVENT COMPLETED:",
                event_id
            )

            break

        # If cargo is full, deliver and revisit
        # the same coordinate.
        if result == "full":

            if not return_to_service(service_station):
                return False

            if not deliver_cargo(depot_station):
                return False

            if not return_to_service(service_station):
                return False

            if not travel_to_coordinate(x, y):
                return False

    # Return to service after completing the event.
    if not return_to_service(service_station):
        return False

    if not deliver_cargo(depot_station):
        return False

    return True


# ==========================================
# MAIN
# ==========================================

def run():

    print("=== URANIUM COLLECTOR v1.0 ===")
    print("OUTPOST:", OUTPOST_ID)
    print("WEATHER ARCHIVE:", WEATHER_STATE_KEY)
    print("COLLECTOR ARCHIVE:", COLLECTOR_STATE_KEY)

    if not self.is_plated():

        print("ERROR: SHIELDED ARMOR REQUIRED")

        self.set_status(
            "Uranium collection requires shield plating",
            "error"
        )

        return

    print("SHIELDED ARMOR: OK")
    print("DRONE:", self.id)

    print(
        "OIL:",
        self.oil_tank.level(),
        "/",
        self.oil_tank.capacity()
    )

    initialize_collector_state()

    service_station, depot_station = resolve_components()

    if (
        service_station is None
        or depot_station is None
    ):

        print("COMPONENT RESOLUTION FAILED")
        return

    print("SERVICE STATION:", service_station.id)
    print("DRONE STATION:", depot_station.id)

    # Deliver cargo left aboard after a restart.
    if get_cargo_items():

        if not return_to_service(service_station):
            return

        if not deliver_cargo(depot_station):
            return

    # Events that returned "empty" are skipped
    # until all currently ready events have been checked.
    skipped_event_ids = set()

    while True:

        events = get_ready_events(
            skipped_event_ids
        )

        if not events:

            if skipped_event_ids:

                print(
                    "NO COLLECTIBLE URANIUM FOUND IN CURRENT EVENT PASS"
                )

                print(
                    "PENDING EVENTS WILL BE RETRIED"
                )

                skipped_event_ids.clear()

            self.set_status(
                "Waiting for uranium weather events"
            )

            sleep(POLL_INTERVAL)
            continue

        event = events[0]

        result = process_event(
            event,
            service_station,
            depot_station
        )

        if result == "empty":

            skipped_event_ids.add(
                event["event_id"]
            )

            print(
                "EVENT SKIPPED UNTIL NEXT PASS:",
                event["event_id"]
            )

            continue

        if result is False:

            print(
                "URANIUM COLLECTION ERROR:",
                event["event_id"]
            )

            self.set_status(
                "Uranium collection stopped by error",
                "error"
            )

            return

        print(
            "URANIUM EVENT CYCLE COMPLETED:",
            event["event_id"]
        )


run()
