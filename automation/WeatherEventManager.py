# ==========================================
# WEATHER EVENT MANAGER v1.5
#
# ARCHIVE STORM RESIDUE EVENTS
# INTEGRATE STORM OBSERVATIONS
# ==========================================

WEATHER_STATION_IDS = (
    "weather_station_2",
    "weather_station_3",
    "weather_station_4",
    "weather_station_5",
    "weather_station_6",
)

STATE_KEY = "weather.storm.events"

POLL_INTERVAL = 2
ARCHIVE_RETRY_INTERVAL = 1

MAX_PENDING_EVENTS = 50
MAX_READY_EVENTS = 50
MAX_COMPLETED_EVENT_IDS = 20

STORM_END_RECEIVE_GRACE_HOURS = 4.0

VALID_CHANNELS = (
    "broadcast",
    "frozen",
    "coastal",
    "geothermal",
    "volcanic",
    "deep",
)

RESIDUE_LIFETIMES = {
    "dust": 48.0,
    "thunderstorm": 96.0,
}

notebook = get_component("notebook")
clock = get_component("clock")

if notebook is None:
    raise RuntimeError("Data Archive unavailable")

if clock is None:
    raise RuntimeError("Game clock unavailable")


# ==========================================
# VALUE ACCESS
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def is_number(value):

    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
    )


# ==========================================
# EVENT CLASSIFICATION
# ==========================================

def get_storm_kind(event_id):

    if not isinstance(event_id, str):
        return None

    if event_id.startswith("storm_dust_"):
        return "dust"

    if event_id.startswith("storm_"):
        return "thunderstorm"

    return None


# ==========================================
# STATE
# ==========================================

def create_initial_state():

    return {
        "events": {},
        "storm_observations": {},
        "completed_event_ids": [],
    }


def validate_state(state):

    return (
        isinstance(state, dict)
        and isinstance(state.get("events"), dict)
        and isinstance(state.get("storm_observations"), dict)
    )


def add_completed_event_id(completed_ids, event_id):

    if event_id in completed_ids:
        completed_ids.remove(event_id)

    completed_ids.append(event_id)

    return completed_ids[-MAX_COMPLETED_EVENT_IDS:]


def trim_event_history(state, now_game_hour=None):

    if not validate_state(state):
        return state

    events = state["events"]
    observations = state["storm_observations"]

    completed_ids = state.get("completed_event_ids")

    if not isinstance(completed_ids, list):
        completed_ids = []

    pending_ids = []
    ready_ids = []

    for event_id, event in list(events.items()):

        if not isinstance(event, dict):
            events.pop(event_id, None)
            observations.pop(event_id, None)
            continue

        status = event.get("status")

        if status == "collecting":
            pending_ids.append(event_id)
            continue

        if status == "conflict":

            events.pop(event_id, None)
            observations.pop(event_id, None)

            completed_ids = add_completed_event_id(
                completed_ids,
                event_id
            )

            continue

        if status == "ready" and now_game_hour is not None:

            storm_kind = event.get("storm_kind")
            lifetime = RESIDUE_LIFETIMES.get(storm_kind)
            dissipates_at = event.get("storm_dissipates_at_gh")

            if (
                lifetime is not None
                and is_number(dissipates_at)
                and now_game_hour >= dissipates_at + lifetime
            ):

                events.pop(event_id, None)
                observations.pop(event_id, None)

                completed_ids = add_completed_event_id(
                    completed_ids,
                    event_id
                )

        if status == "ready" and event_id in events:

            ready_at = event.get("ready_game_hour")

            if not is_number(ready_at):
                ready_at = None

            ready_ids.append((
                ready_at,
                len(ready_ids),
                event_id
            ))

    excess = len(pending_ids) - MAX_PENDING_EVENTS

    if excess > 0:

        for event_id in pending_ids[:excess]:

            events.pop(event_id, None)
            observations.pop(event_id, None)

            completed_ids = add_completed_event_id(
                completed_ids,
                event_id
            )

    ready_ids.sort(
        key=lambda item: (
            item[0] is not None,
            item[0] if item[0] is not None else 0,
            item[1]
        )
    )

    ready_excess = len(ready_ids) - MAX_READY_EVENTS

    if ready_excess > 0:

        for ready_at, original_order, event_id in ready_ids[:ready_excess]:

            events.pop(event_id, None)
            observations.pop(event_id, None)

            completed_ids = add_completed_event_id(
                completed_ids,
                event_id
            )

    state["completed_event_ids"] = (
        completed_ids[-MAX_COMPLETED_EVENT_IDS:]
    )

    return state


def initialize_archive():

    def initialize(current):

        if current is None:
            return create_initial_state()

        if not validate_state(current):
            return current

        if not isinstance(
            current.get("completed_event_ids"),
            list
        ):
            current["completed_event_ids"] = []

        return trim_event_history(
            current,
            clock.elapsed_game_hours()
        )

    while True:

        result = notebook.transaction(
            STATE_KEY,
            create_initial_state(),
            initialize
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            raise RuntimeError(
                "Weather archive initialization failed: "
                + str(status)
            )

        break

    state = notebook.get(STATE_KEY, None)

    if not validate_state(state):
        raise RuntimeError("Invalid weather archive state")

    return state


def cleanup_expired_events():

    def updater(state):

        if not validate_state(state):
            return state

        return trim_event_history(
            state,
            clock.elapsed_game_hours()
        )

    while True:

        result = notebook.transaction(
            STATE_KEY,
            create_initial_state(),
            updater
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            print("WEATHER ARCHIVE CLEANUP FAILED:", status)
            return None

        break

    state = notebook.get(STATE_KEY, None)

    if validate_state(state):
        initialize_event_cache(state)

    return state


# ==========================================
# STORM OBSERVATION INTEGRATION
# ==========================================

def attach_event_observations(state, event_id):

    if not validate_state(state):
        return False

    event = state["events"].get(event_id)

    if (
        not isinstance(event, dict)
        or event.get("status") != "ready"
    ):
        return False

    station_records = state["storm_observations"].get(event_id)

    if not isinstance(station_records, dict):
        return False

    observation_count = 0

    for record in station_records.values():

        if not isinstance(record, dict):
            continue

        estimate = record.get("estimated_dissipation_gh")

        if is_number(estimate):
            observation_count += 1

    if event.get("storm_observation_count") == observation_count:
        return False

    event["storm_observation_count"] = observation_count

    return True


# ==========================================
# IN-MEMORY EVENT CACHE
# ==========================================

event_cache = {}


def cache_event(event_id, event):

    if not isinstance(event, dict):
        return

    status = event.get("status")

    cached = {
        "status": status,
        "total": event.get("total"),
        "packets": {},
    }

    packets = event.get("packets")

    if status == "collecting" and isinstance(packets, dict):

        for number in packets:

            cached["packets"][str(number)] = True

    event_cache[event_id] = cached


def initialize_event_cache(state):

    event_cache.clear()

    if not validate_state(state):
        return

    for event_id, event in state["events"].items():
        cache_event(event_id, event)


def should_skip_packet(packet):

    event_id = packet["event_id"]

    state = notebook.get(STATE_KEY, None)

    if validate_state(state):

        completed_ids = state.get("completed_event_ids", [])

        if event_id in completed_ids:
            return True

        event = state["events"].get(event_id)

        if isinstance(event, dict):

            if event.get("status") == "ready":
                return True

            packets = event.get("packets")

            if (
                isinstance(packets, dict)
                and str(packet["number"]) in packets
            ):
                return True

    cached = event_cache.get(event_id)

    if not isinstance(cached, dict):
        return False

    if cached.get("status") == "ready":
        return True

    if cached.get("status") == "collecting":

        return (
            str(packet["number"])
            in cached.get("packets", {})
        )

    return False


# ==========================================
# PACKET VALIDATION
# ==========================================

def validate_packet(record):

    event_id = get_value(record, "event_id")
    number = get_value(record, "number")
    total = get_value(record, "total")
    channel = get_value(record, "channel")
    data = get_value(record, "data")
    checksum = get_value(record, "checksum")
    emitted_at = get_value(record, "emitted_at_gh")
    expires_at = get_value(record, "expires_at_gh")
    source_station_id = get_value(record, "source_station_id")

    if not isinstance(event_id, str) or not event_id:
        return None

    storm_kind = get_storm_kind(event_id)

    if storm_kind is None:
        return None

    if (
        not isinstance(number, int)
        or isinstance(number, bool)
        or not isinstance(total, int)
        or isinstance(total, bool)
    ):
        return None

    if number < 1 or total < 1 or number > total:
        return None

    if channel not in VALID_CHANNELS:
        return None

    if not isinstance(data, str):
        return None

    if (
        not isinstance(checksum, int)
        or isinstance(checksum, bool)
    ):
        return None

    if not is_number(emitted_at) or not is_number(expires_at):
        return None

    if expires_at <= emitted_at:
        return None

    if (
        not isinstance(source_station_id, str)
        or not source_station_id
    ):
        return None

    fields = data.split("|")

    if len(fields) != 5:
        return None

    try:
        data_number = int(fields[1])
        data_total = int(fields[2])
        dx = int(fields[3])
        dy = int(fields[4])

    except Exception:
        return None

    if fields[0] != event_id:
        return None

    if data_number != number or data_total != total:
        return None

    if any(ord(character) > 127 for character in data):
        return None

    calculated_checksum = sum(
        ord(character)
        for character in data
    )

    if calculated_checksum != checksum:
        return None

    dissipates_at = (
        float(expires_at)
        - STORM_END_RECEIVE_GRACE_HOURS
    )

    return {
        "event_id": event_id,
        "number": number,
        "total": total,
        "channel": channel,
        "storm_kind": storm_kind,
        "data": data,
        "checksum": checksum,
        "dx": dx,
        "dy": dy,
        "emitted_at_gh": float(emitted_at),
        "expires_at_gh": float(expires_at),
        "storm_dissipates_at_gh": dissipates_at,
        "source_station_id": source_station_id,
    }


# ==========================================
# STORED PACKET VALIDATION
# ==========================================

def validate_stored_packet(
    event_id,
    number,
    total,
    packet
):

    if not isinstance(packet, dict):
        return False

    if (
        not isinstance(number, int)
        or isinstance(number, bool)
        or number < 1
        or number > total
    ):
        return False

    if packet.get("number") != number:
        return False

    if packet.get("total") != total:
        return False

    data = packet.get("data")

    if not isinstance(data, str):
        return False

    if any(ord(character) > 127 for character in data):
        return False

    fields = data.split("|")

    if len(fields) != 5 or fields[0] != event_id:
        return False

    try:
        data_number = int(fields[1])
        data_total = int(fields[2])
        dx = int(fields[3])
        dy = int(fields[4])

    except Exception:
        return False

    if data_number != number or data_total != total:
        return False

    if (
        not isinstance(packet.get("dx"), int)
        or isinstance(packet.get("dx"), bool)
        or not isinstance(packet.get("dy"), int)
        or isinstance(packet.get("dy"), bool)
    ):
        return False

    if packet["dx"] != dx or packet["dy"] != dy:
        return False

    checksum = packet.get("checksum")

    if (
        not isinstance(checksum, int)
        or isinstance(checksum, bool)
    ):
        return False

    calculated_checksum = sum(
        ord(character)
        for character in data
    )

    return calculated_checksum == checksum


# ==========================================
# EVENT CONFLICT
# ==========================================

def mark_event_conflict(event, reason):

    event["status"] = "conflict"
    event["coordinate"] = None
    event["conflict_reason"] = reason

    event.pop("packets", None)


# ==========================================
# COORDINATE RECONSTRUCTION
# ==========================================

def reconstruct_coordinate(event):

    if not isinstance(event, dict):
        return None

    if event.get("status") == "conflict":
        return None

    total = event.get("total")
    packets = event.get("packets")
    event_id = event.get("event_id")

    if (
        not isinstance(total, int)
        or isinstance(total, bool)
        or total < 1
    ):
        return None

    if not isinstance(event_id, str) or not event_id:
        return None

    if not isinstance(packets, dict):
        return None

    if len(packets) != total:
        return None

    x = 0
    y = 0

    for number in range(1, total + 1):

        packet = packets.get(str(number))

        if not validate_stored_packet(
            event_id,
            number,
            total,
            packet
        ):
            return None

        x += packet["dx"]
        y += packet["dy"]

    return {
        "x": x,
        "y": y,
    }


# ==========================================
# ARCHIVE UPDATE
# ==========================================

def save_packet(packet):

    event_id = packet["event_id"]
    packet_number = str(packet["number"])

    outcome = {
        "duplicate": False,
        "conflict": False,
        "conflict_reason": None,
        "became_ready": False,
        "event_created": False,
    }

    def updater(state):

        if not validate_state(state):
            return state

        completed_ids = state.get("completed_event_ids", [])

        if event_id in completed_ids:
            outcome["duplicate"] = True
            return state

        events = state["events"]
        event = events.get(event_id)

        if event is None:

            event = {
                "event_id": event_id,
                "total": packet["total"],
                "channel": packet["channel"],
                "storm_kind": packet["storm_kind"],
                "emitted_at_gh": packet["emitted_at_gh"],
                "expires_at_gh": packet["expires_at_gh"],
                "storm_dissipates_at_gh": (
                    packet["storm_dissipates_at_gh"]
                ),
                "packets": {},
                "status": "collecting",
                "coordinate": None,
            }

            events[event_id] = event
            outcome["event_created"] = True

        if not isinstance(event, dict):
            outcome["duplicate"] = True
            return state

        if event.get("status") == "ready":
            outcome["duplicate"] = True
            return state

        # One storm event can distribute packets across multiple
        # biome channels. Channel is packet metadata, not event identity.
        # The packet count and receive window must still match.

        if (
            event.get("total") != packet["total"]
            or event.get("emitted_at_gh") != packet["emitted_at_gh"]
            or event.get("expires_at_gh") != packet["expires_at_gh"]
        ):
            outcome["duplicate"] = True
            return state

        packets = event.get("packets")

        if not isinstance(packets, dict):
            outcome["duplicate"] = True
            return state

        # Keep the first checksum-valid record for each packet number.
        # Ignore all later copies of that number.

        if packet_number in packets:
            outcome["duplicate"] = True
            return state

        packets[packet_number] = {
            "number": packet["number"],
            "total": packet["total"],
            "data": packet["data"],
            "checksum": packet["checksum"],
            "dx": packet["dx"],
            "dy": packet["dy"],
        }

        if len(packets) == event["total"]:

            coordinate = reconstruct_coordinate(event)

            if coordinate is None:

                mark_event_conflict(
                    event,
                    "complete packet set failed validation"
                )

                outcome["conflict"] = True
                outcome["conflict_reason"] = (
                    "complete packet set failed validation"
                )

            else:

                event["coordinate"] = coordinate
                event["status"] = "ready"

                event["ready_game_hour"] = (
                    clock.elapsed_game_hours()
                )

                event.pop("conflict_reason", None)
                event.pop("packets", None)

                attach_event_observations(
                    state,
                    event_id
                )

                outcome["became_ready"] = True

        trim_event_history(
            state,
            clock.elapsed_game_hours()
        )

        return state

    while True:

        result = notebook.transaction(
            STATE_KEY,
            create_initial_state(),
            updater
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            raise RuntimeError(
                "Weather archive update failed: "
                + str(status)
            )

        break

    state = notebook.get(STATE_KEY, None)

    if validate_state(state):

        event = state["events"].get(event_id)

        if isinstance(event, dict):
            cache_event(event_id, event)
        else:
            event_cache.pop(event_id, None)

    return state, outcome


# ==========================================
# TRANSMISSION COLLECTION
# ==========================================

def collect_station_transmissions(station_id):

    station = get_component(station_id)

    if station is None:
        return 0

    receiver = get_value(station, "signal_receiver")

    if receiver is None:
        return 0

    transmissions = receiver.transmissions()

    if transmissions is None:
        return 0

    received_count = 0

    for record in transmissions:

        packet = validate_packet(record)

        if packet is None:
            continue

        if should_skip_packet(packet):
            continue

        updated_state, outcome = save_packet(packet)

        if not validate_state(updated_state):
            continue

        event = updated_state["events"].get(packet["event_id"])

        if outcome["conflict"]:

            print(
                "WEATHER EVENT CONFLICT:",
                packet["event_id"],
                "PACKET:",
                packet["number"],
                "REASON:",
                outcome["conflict_reason"]
            )

            continue

        if outcome["duplicate"]:
            continue

        received_count += 1

        if (
            outcome["became_ready"]
            and isinstance(event, dict)
            and event.get("status") == "ready"
        ):

            coordinate = event["coordinate"]

            print(
                "WEATHER EVENT READY:",
                packet["event_id"],
                event["storm_kind"],
                "COORDINATE:",
                coordinate["x"],
                coordinate["y"],
                "PACKETS:",
                packet["total"]
            )

    return received_count


# ==========================================
# MAIN
# ==========================================

saved_state = initialize_archive()

initialize_event_cache(saved_state)

print("=== WEATHER EVENT MANAGER v1.5 ===")
print("WEATHER STATIONS:", WEATHER_STATION_IDS)
print("ARCHIVE KEY:", STATE_KEY)

saved_events = saved_state.get("events", {})

ready_count = sum(
    1
    for event in saved_events.values()
    if (
        isinstance(event, dict)
        and event.get("status") == "ready"
    )
)

pending_count = sum(
    1
    for event in saved_events.values()
    if (
        isinstance(event, dict)
        and event.get("status") == "collecting"
    )
)

print("READY EVENTS:", ready_count)
print("PENDING EVENTS:", pending_count)

while True:

    cleanup_expired_events()

    for station_id in WEATHER_STATION_IDS:

        try:
            collect_station_transmissions(station_id)

        except Exception as error:

            print(
                "WEATHER STATION ERROR:",
                station_id,
                str(error)
            )

    sleep(POLL_INTERVAL)