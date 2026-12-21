# ==========================================
# BIO SPECIMEN COLLECTOR
#
# - Receive fragment requests through Signal Bus.
# - Collect only the requested cataloged fragment.
# - Keep cargo until Bio Lab receives it.
# ==========================================


# ==========================================
# TARGET SELECTION
# ==========================================

def select_target(collector, required):

    if not required:
        return None

    locations = collector.scan()

    for location in locations:

        if not location.cataloged:
            continue

        if location.fragment_id not in required:
            continue

        return location

    return None


# ==========================================
# HELPERS
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def send_result(comms, channel, payload):

    result = comms.send(
        channel,
        payload
    )

    if get_value(result, "status") != "ok":

        print(
            "COLLECTOR RESULT SEND FAILED:",
            get_value(result, "message", "")
        )

        return False

    return True


def make_result(collector, command, status, **kwargs):

    response = {
        "request_id": command.get("request_id"),
        "collector_id": collector.id,
        "fragment_id": command.get("fragment_id"),
        "status": status,
    }

    response.update(kwargs)

    return response


# ==========================================
# REQUEST PROCESSING
# ==========================================

def process_request(collector, comms, command):

    if not isinstance(command, dict):

        print("INVALID COLLECTION REQUEST")

        return

    request_id = command.get("request_id")
    fragment_id = command.get("fragment_id")
    reply_channel = command.get("reply_channel")

    if not request_id or not fragment_id or not reply_channel:

        print("INVALID COLLECTION REQUEST")

        return

    print("------------------------------------------")
    print("COLLECTION REQUEST:", fragment_id)
    print("REQUEST ID:", request_id)

    if collector.cargo is not None:

        print("COLLECTOR CARGO OCCUPIED")

        send_result(
            comms,
            reply_channel,
            make_result(
                collector,
                command,
                "cargo_occupied"
            )
        )

        return

    location = select_target(
        collector,
        {
            fragment_id: 1
        }
    )

    if location is None:

        print("FRAGMENT NOT FOUND:", fragment_id)

        send_result(
            comms,
            reply_channel,
            make_result(
                collector,
                command,
                "not_found"
            )
        )

        return

    print("TARGET LOCATION:", location.coords)
    print("DISTANCE:", location.distance)

    collector.set_status(
        "Collecting " + fragment_id
    )

    result = collector.collect(
        location.coords
    )

    if result.status == "ok":

        print("FRAGMENT COLLECTED:", fragment_id)

        response = make_result(
            collector,
            command,
            "collected",
            coords=location.coords
        )

        collector.set_status(
            "Collected " + fragment_id
        )

    else:

        print(
            "COLLECTION FAILED:",
            fragment_id,
            result.status,
            result.message
        )

        response = make_result(
            collector,
            command,
            result.status,
            message=result.message
        )

        collector.set_status(
            "Collection failed: " + str(result.status),
            "error"
        )

    send_result(
        comms,
        reply_channel,
        response
    )

    print("------------------------------------------")


# ==========================================
# MAIN
# ==========================================

def run(collector, poll_interval=2):

    command_channel = (
        "bio.recipe.command."
        + collector.outpost.id
        + "."
        + collector.id
    )

    comms = get_component("comms")

    print("=== BIO SPECIMEN COLLECTOR v1.1 ===")
    print("COLLECTOR:", collector.id)
    print("OUTPOST:", collector.outpost.id)
    print("BIOME:", collector.outpost.biome)
    print("COMMAND CHANNEL:", command_channel)

    if comms is None:

        print("SIGNAL BUS UNAVAILABLE")

        collector.set_status(
            "Signal Bus unavailable",
            "error"
        )

        return

    while True:

        if collector.cargo is not None:

            collector.set_status(
                "Waiting for Bio Lab to receive specimen"
            )

            sleep(poll_interval)

            continue

        received = comms.receive(
            command_channel
        )

        if received is None:

            sleep(poll_interval)

            continue

        if get_value(received, "status") == "empty":

            sleep(poll_interval)

            continue

        packet = get_value(
            received,
            "packet"
        )

        if packet is None:

            sleep(poll_interval)

            continue

        command = get_value(
            packet,
            "value"
        )

        process_request(
            collector,
            comms,
            command
        )