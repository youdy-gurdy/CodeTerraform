# ==========================================
# URANIUM COLLECTOR v1.0
#
# DESIGN:
# - Read ready coordinates from WeatherDataCollector.
# - Fly to the supplied coordinate.
# - Collect weather residue using self.collect().
# - Refuel at Drone Service Station.
# - Deliver raw uranium through Storage Manager to Lead Cask.
# - Mark weather events recovered only after confirmed delivery.
# - Persist completed event IDs across restarts.
# ==========================================


# ==========================================
# CONFIGURATION
# ==========================================

OUTPOST_ID = "outpost_18"

WEATHER_STATE_KEY = "weather.uranium.events"
COLLECTOR_STATE_KEY = "uranium.collector.events"

THROTTLE = 1.0
REFUEL_TARGET = 1.0

POLL_INTERVAL = 5
ARCHIVE_RETRY_INTERVAL = 1

MAX_COMPLETED_EVENTS = 100


# ==========================================
# COMPONENTS
# ==========================================

notebook = get_component("notebook")

if notebook is None:
    raise RuntimeError("Data Archive unavailable")


from storage.logistics.transfer import execute_drone_cargo_transfer_auto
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


def trim_completed_events(state):

    if not validate_collector_state(state):
        return state

    completed = state["completed"]

    excess = len(completed) - MAX_COMPLETED_EVENTS

    if excess > 0:

        old_ids = list(completed.keys())[:excess]

        for event_id in old_ids:
            del completed[event_id]

    return state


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

            status = get_value(result, "status")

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

    def maintenance(state):

        if not validate_collector_state(state):
            return state

        return trim_completed_events(state)

    while True:

        result = notebook.transaction(
            COLLECTOR_STATE_KEY,
            create_initial_state(),
            maintenance
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            raise RuntimeError(
                "Collector state maintenance failed: "
                + str(status)
            )

        break

    return notebook.get(
        COLLECTOR_STATE_KEY,
        None
    )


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

        return trim_completed_events(state)

    while True:

        result = notebook.transaction(
            COLLECTOR_STATE_KEY,
            create_initial_state(),
            updater
        )

        status = get_value(result, "status")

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
# WEATHER ARCHIVE STATUS
# ==========================================

def mark_weather_event_recovered(event_id):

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
            event["status"] = "recovered"

        return state

    while True:

        result = notebook.transaction(
            WEATHER_STATE_KEY,
            {"version": 1, "events": {}},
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
        WEATHER_STATE_KEY,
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
        and event.get("status") == "recovered"
    )


# ==========================================
# READY COORDINATES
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

        if event.get("status") != "ready":
            continue

        if not event_id.startswith("storm_dust_"):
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

def resolve_service_station():

    outpost = get_component(OUTPOST_ID)

    if outpost is None:
        print("OUTPOST NOT FOUND:", OUTPOST_ID)
        return None

    service_refs = outpost.buildings(
        "drone_service_station"
    )

    if len(service_refs) != 1:

        print(
            "INVALID SERVICE STATION COUNT:",
            len(service_refs)
        )

        return None

    service_station = get_component(
        service_refs[0].id
    )

    if (
        service_station is None
        or service_station.type_id != "drone_service_station"
    ):
        print("SERVICE STATION INVALID")
        return None

    return service_station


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
# TRAVEL
# ==========================================

def travel_to_coordinate(x, y):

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


def deliver_cargo():

    items = get_cargo_items()

    if not items:
        return True

    if items != ["raw_uranium"]:
        print(
            "UNEXPECTED DRONE CARGO:",
            items
        )
        return False

    self.set_status(
        "Delivering uranium to Lead Cask"
    )

    while True:

        items = get_cargo_items()

        if not items:
            print("LEAD CASK DELIVERY COMPLETED")
            return True

        if items != ["raw_uranium"]:
            print(
                "UNEXPECTED DRONE CARGO:",
                items
            )
            return False

        before = get_cargo_count("raw_uranium")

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
            self.id,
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
        after = get_cargo_count("raw_uranium")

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
# COLLECT
# ==========================================

def collect_at_coordinate():

    collected = False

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
# PROCESS ONE COORDINATE
# ==========================================

def process_event(
    event,
    service_station
):

    event_id = event["event_id"]
    x = event["x"]
    y = event["y"]
    collected_any = get_cargo_count("raw_uranium") > 0

    print(
        "STARTING URANIUM EVENT:",
        event_id,
        "COORDINATE:",
        x,
        y
    )

    if not return_to_service(service_station):
        return False

    if not travel_to_coordinate(x, y):
        return False

    while True:

        result = collect_at_coordinate()

        if result == "error":
            return False

        if result == "empty":

            if not collected_any:
                print(
                    "EVENT LEFT PENDING:",
                    event_id
                )
                return "empty"

            break

        if result == "complete":

            collected_any = True
            break

        if result == "full":

            if get_cargo_count("raw_uranium") <= 0:
                print("CARGO FULL WITHOUT RAW URANIUM")
                return False

            collected_any = True

            if not return_to_service(service_station):
                return False

            if not deliver_cargo():
                return False

            if not return_to_service(service_station):
                return False

            if not travel_to_coordinate(x, y):
                return False

    if not return_to_service(service_station):
        return False

    if not deliver_cargo():
        return False

    if get_cargo_items():
        print(
            "CARGO REMAINS AFTER DELIVERY:",
            get_cargo_items()
        )
        return False

    if not mark_weather_event_recovered(event_id):
        return False

    mark_event_completed(event_id)

    print(
        "WEATHER EVENT RECOVERED:",
        event_id
    )

    return True


# ==========================================
# MAIN
# ==========================================

def run():

    print("=== URANIUM COLLECTOR v1.2 ===")
    print("OUTPOST:", OUTPOST_ID)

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

    service_station = resolve_service_station()

    if service_station is None:
        print("COMPONENT RESOLUTION FAILED")
        return

    print("SERVICE STATION:", service_station.id)

    # Deliver raw uranium left aboard after a restart.
    if get_cargo_items():

        if not return_to_service(service_station):
            return

        if not deliver_cargo():
            return

    skipped_event_ids = set()

    while True:

        events = get_ready_events(
            skipped_event_ids
        )

        if not events:

            if skipped_event_ids:
                skipped_event_ids.clear()

            self.set_status(
                "Waiting for uranium weather events"
            )

            sleep(POLL_INTERVAL)
            continue

        event = events[0]

        result = process_event(
            event,
            service_station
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
