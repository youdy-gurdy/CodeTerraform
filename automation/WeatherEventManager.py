# ==========================================
# WEATHER EVENT MANAGER v1.0
# ==========================================

WEATHER_STATION_IDS = (
    "weather_station_2",
    "weather_station_3",
    "weather_station_4",
    "weather_station_5",
    "weather_station_6",
)

STATE_KEY = "weather.uranium.events"

POLL_INTERVAL = 2
ARCHIVE_RETRY_INTERVAL = 1

MAX_PENDING_EVENTS = 50
MAX_FINISHED_EVENTS = 100


notebook = get_component("notebook")

if notebook is None:
    raise RuntimeError("Data Archive unavailable")


# ==========================================
# VALUE ACCESS
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


# ==========================================
# STATE
# ==========================================

def create_initial_state():

    return {
        "version": 1,
        "events": {},
    }


def validate_state(state):

    return (
        isinstance(state, dict)
        and state.get("version") == 1
        and isinstance(state.get("events"), dict)
    )


def trim_event_history(state):

    if not validate_state(state):
        return state

    pending_ids = []
    finished_ids = []

    for event_id, event in state["events"].items():

        if not isinstance(event, dict):
            continue

        status = event.get("status")

        if status == "collecting":
            pending_ids.append(event_id)

        elif status in ("ready", "conflict"):
            finished_ids.append(event_id)

    excess = len(pending_ids) - MAX_PENDING_EVENTS

    if excess > 0:
        for event_id in pending_ids[:excess]:
            del state["events"][event_id]

    excess = len(finished_ids) - MAX_FINISHED_EVENTS

    if excess > 0:
        for event_id in finished_ids[:excess]:
            state["events"].pop(event_id, None)

    return state


def initialize_archive():

    state = notebook.get(
        STATE_KEY,
        None
    )

    if state is None:

        def updater(current):
            return create_initial_state()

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
                    "Weather archive initialization failed: "
                    + str(status)
                )

            break

        state = notebook.get(STATE_KEY, None)

    if not validate_state(state):
        raise RuntimeError("Invalid weather archive state")

    def maintenance(state):

        if not validate_state(state):
            return state

        return trim_event_history(state)

    while True:

        result = notebook.transaction(
            STATE_KEY,
            create_initial_state(),
            maintenance
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            raise RuntimeError(
                "Weather archive maintenance failed: "
                + str(status)
            )

        break

    return notebook.get(STATE_KEY, None)


# ==========================================
# PACKET VALIDATION
# ==========================================

def validate_packet(record):

    event_id = get_value(record, "event_id")
    number = get_value(record, "number")
    total = get_value(record, "total")
    data = get_value(record, "data")
    checksum = get_value(record, "checksum")

    if not isinstance(event_id, str) or not event_id:
        return None

    if (
        not isinstance(number, int)
        or isinstance(number, bool)
    ):
        return None

    if (
        not isinstance(total, int)
        or isinstance(total, bool)
    ):
        return None

    if number < 1 or total < 1 or number > total:
        return None

    if not isinstance(data, str):
        return None

    if (
        not isinstance(checksum, int)
        or isinstance(checksum, bool)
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

    if data_number != number:
        return None

    if data_total != total:
        return None

    if any(ord(character) > 127 for character in data):
        return None

    calculated_checksum = sum(
        ord(character)
        for character in data
    )

    if calculated_checksum != checksum:
        return None

    return {
        "event_id": event_id,
        "number": number,
        "total": total,
        "data": data,
        "checksum": checksum,
        "dx": dx,
        "dy": dy,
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

    if len(fields) != 5:
        return False

    if fields[0] != event_id:
        return False

    try:
        data_number = int(fields[1])
        data_total = int(fields[2])
        dx = int(fields[3])
        dy = int(fields[4])

    except Exception:
        return False

    if data_number != number:
        return False

    if data_total != total:
        return False

    if (
        not isinstance(packet.get("dx"), int)
        or isinstance(packet.get("dx"), bool)
    ):
        return False

    if (
        not isinstance(packet.get("dy"), int)
        or isinstance(packet.get("dy"), bool)
    ):
        return False

    if packet["dx"] != dx or packet["dy"] != dy:
        return False

    # New records contain the original checksum.
    # Older Archive records were already checksum-validated
    # before being saved, but did not store the checksum.

    if "checksum" in packet:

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

        if calculated_checksum != checksum:
            return False

    return True


# ==========================================
# EVENT CONFLICT
# ==========================================

def mark_event_conflict(event, reason):

    event["status"] = "conflict"
    event["coordinate"] = None
    event["conflict_reason"] = reason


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
    }

    def updater(state):

        if not validate_state(state):
            return state

        events = state["events"]
        event = events.get(event_id)

        if event is None:

            event = {
                "event_id": event_id,
                "total": packet["total"],
                "packets": {},
                "status": "collecting",
                "coordinate": None,
            }

            events[event_id] = event

        if not isinstance(event, dict):
            return state

        # A different total for the same event ID means
        # that the event data is inconsistent.
        if event.get("total") != packet["total"]:

            reason = (
                "total mismatch: stored="
                + str(event.get("total"))
                + " received="
                + str(packet["total"])
            )

            if event.get("status") != "conflict":

                mark_event_conflict(
                    event,
                    reason
                )

            outcome["conflict"] = True
            outcome["conflict_reason"] = reason

            return trim_event_history(state)

        packets = event.get("packets")

        if not isinstance(packets, dict):

            mark_event_conflict(
                event,
                "invalid packet archive"
            )

            outcome["conflict"] = True
            outcome["conflict_reason"] = "invalid packet archive"

            return trim_event_history(state)

        existing = packets.get(packet_number)

        if existing is not None:

            # Same packet number and same content:
            # ignore as a normal duplicate.
            if (
                isinstance(existing, dict)
                and existing.get("data") == packet["data"]
            ):

                outcome["duplicate"] = True

                return trim_event_history(state)

            # Same packet number but different content:
            # never overwrite either copy.
            reason = (
                "different data for packet "
                + packet_number
            )

            if event.get("status") != "conflict":

                mark_event_conflict(
                    event,
                    reason
                )

            outcome["conflict"] = True
            outcome["conflict_reason"] = reason

            return trim_event_history(state)

        # Once a conflict is detected, this event
        # must never be reconstructed automatically.
        if event.get("status") == "conflict":
            return state

        # A ready event is complete and immutable.
        # Missing packet numbers should not occur in a valid
        # ready event, so do not append new packets to it.
        if event.get("status") == "ready":

            mark_event_conflict(
                event,
                "new packet received after ready event"
            )

            outcome["conflict"] = True
            outcome["conflict_reason"] = (
                "new packet received after ready event"
            )

            return trim_event_history(state)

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
                event.pop("conflict_reason", None)

                outcome["became_ready"] = True

        return trim_event_history(state)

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

    return state, outcome


# ==========================================
# TRANSMISSION COLLECTION
# ==========================================

def collect_station_transmissions(station_id):

    station = get_component(station_id)

    if station is None:
        return 0

    receiver = get_value(
        station,
        "signal_receiver"
    )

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

        updated_state, outcome = save_packet(packet)

        if not validate_state(updated_state):
            continue

        event = updated_state["events"].get(
            packet["event_id"]
        )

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

print("=== WEATHER EVENT MANAGER v1.3 ===")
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

conflict_count = sum(
    1
    for event in saved_events.values()
    if (
        isinstance(event, dict)
        and event.get("status") == "conflict"
    )
)

print("READY EVENTS:", ready_count)
print("PENDING EVENTS:", pending_count)
print("CONFLICT EVENTS:", conflict_count)

while True:

    for station_id in WEATHER_STATION_IDS:

        try:

            collect_station_transmissions(
                station_id
            )

        except Exception as error:

            print(
                "WEATHER STATION ERROR:",
                station_id,
                str(error)
            )

    sleep(POLL_INTERVAL)
