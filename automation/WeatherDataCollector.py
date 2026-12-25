# ==========================================
# WEATHER DATA COLLECTOR v1.0
#
# DESIGN:
# - Read weather transmissions from all five biomes.
# - Validate packet checksums and packet metadata.
# - Persist received packets in the Data Archive.
# - Reconstruct exact deposit coordinates when all
#   packets for an event have been received.
# - Preserve incomplete and completed events across
#   Automation restarts.
# ==========================================


# ==========================================
# CONFIGURATION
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


# ==========================================
# COMPONENTS
# ==========================================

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
# INITIAL STATE
# ==========================================

def create_initial_state():

    return {
        "version": 1,
        "events": {},
    }


def validate_state(state):

    if not isinstance(state, dict):
        return False

    if state.get("version") != 1:
        return False

    if not isinstance(state.get("events"), dict):
        return False

    return True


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

            status = get_value(
                result,
                "status"
            )

            if status == "busy":
                sleep(ARCHIVE_RETRY_INTERVAL)
                continue

            if status != "ok":
                raise RuntimeError(
                    "Weather archive initialization failed: "
                    + str(status)
                )

            break

        state = notebook.get(
            STATE_KEY,
            None
        )

    if not validate_state(state):
        raise RuntimeError(
            "Invalid weather archive state"
        )

    return state


# ==========================================
# PACKET VALIDATION
# ==========================================

def validate_packet(record):

    event_id = get_value(
        record,
        "event_id"
    )

    number = get_value(
        record,
        "number"
    )

    total = get_value(
        record,
        "total"
    )

    data = get_value(
        record,
        "data"
    )

    checksum = get_value(
        record,
        "checksum"
    )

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

    # The documented data format is:
    # event_id|number|total|dx|dy

    fields = data.split("|")

    if len(fields) != 5:
        return None

    data_event_id = fields[0]

    try:
        data_number = int(fields[1])
        data_total = int(fields[2])
        dx = int(fields[3])
        dy = int(fields[4])

    except Exception:
        return None

    if data_event_id != event_id:
        return None

    if data_number != number:
        return None

    if data_total != total:
        return None

    # Checksum is the sum of ASCII codes.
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
        "dx": dx,
        "dy": dy,
    }


# ==========================================
# COORDINATE RECONSTRUCTION
# ==========================================

def reconstruct_coordinate(event):

    total = event.get("total")
    packets = event.get("packets")

    if not isinstance(total, int):
        return None

    if not isinstance(packets, dict):
        return None

    if len(packets) != total:
        return None

    x = 0
    y = 0

    for number in range(1, total + 1):

        packet = packets.get(str(number))

        if not isinstance(packet, dict):
            return None

        if packet.get("number") != number:
            return None

        if packet.get("total") != total:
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

    def updater(state):

        if not isinstance(state, dict):
            return state

        events = state.get("events")

        if not isinstance(events, dict):
            return state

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

        if event.get("total") != packet["total"]:
            return state

        if event.get("status") == "ready":
            return state

        packets = event.get("packets")

        if not isinstance(packets, dict):
            return state

        # Keep the first valid packet for each number.
        # Repeated identical transmissions are ignored.
        if packet_number in packets:
            return state

        packets[packet_number] = {
            "number": packet["number"],
            "total": packet["total"],
            "data": packet["data"],
            "dx": packet["dx"],
            "dy": packet["dy"],
        }

        if len(packets) == event["total"]:

            coordinate = reconstruct_coordinate(event)

            if coordinate is not None:

                event["coordinate"] = coordinate
                event["status"] = "ready"

        return state

    while True:

        result = notebook.transaction(
            STATE_KEY,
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
                "Weather archive update failed: "
                + str(status)
            )

        break

    return notebook.get(
        STATE_KEY,
        None
    )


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

        previous_state = notebook.get(
            STATE_KEY,
            None
        )

        previous_event = None

        if validate_state(previous_state):

            previous_event = previous_state[
                "events"
            ].get(packet["event_id"])

        was_ready = (
            isinstance(previous_event, dict)
            and previous_event.get("status") == "ready"
        )

        updated_state = save_packet(packet)

        if not validate_state(updated_state):
            continue

        updated_event = updated_state[
            "events"
        ].get(packet["event_id"])

        received_count += 1

        # Report only when an event becomes complete.
        if (
            not was_ready
            and isinstance(updated_event, dict)
            and updated_event.get("status") == "ready"
        ):

            coordinate = updated_event["coordinate"]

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

initialize_archive()

print("=== WEATHER DATA COLLECTOR v1.0 ===")
print("WEATHER STATIONS:", WEATHER_STATION_IDS)
print("ARCHIVE KEY:", STATE_KEY)

saved_state = notebook.get(
    STATE_KEY,
    create_initial_state()
)

saved_events = saved_state.get(
    "events",
    {}
)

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

print("RESTORED READY EVENTS:", ready_count)
print("RESTORED INCOMPLETE EVENTS:", pending_count)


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