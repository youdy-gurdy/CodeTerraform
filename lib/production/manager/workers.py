# ==========================================
# PRODUCTION
# WORKERS v1.1
# ==========================================


def receive_messages(comms, channel):

    messages = []

    while True:

        received = comms.receive(channel)

        if received is None:
            break

        if getattr(received, "status", None) == "empty":
            break

        packet = getattr(received, "packet", None)

        if packet is None:
            continue

        value = getattr(packet, "value", None)

        if isinstance(value, dict):
            messages.append(value)

    return messages


def update_workers(
    comms,
    status_channel,
    worker_status,
    cycle,
    heartbeat_timeout
):

    for message in receive_messages(
        comms,
        status_channel
    ):

        machine_id = message.get("machine_id")

        if not machine_id:
            continue

        worker_status[machine_id] = {
            "data": message,
            "last_seen": cycle,
        }

    for machine_id in list(worker_status.keys()):

        if (
            cycle - worker_status[machine_id]["last_seen"]
            > heartbeat_timeout
        ):

            del worker_status[machine_id]


def is_worker_available(data, machine_type):

    if not isinstance(data, dict):
        return False

    if data.get("orphan_managed") is not False:
        return False

    if data.get("running") is not False:
        return False

    if data.get("active_request") is not None:
        return False

    if data.get("progress") != 0:
        return False

    if data.get("input_count") != 0:
        return False

    if data.get("output_count") != 0:
        return False

    input_items = data.get("input_items")
    output_items = data.get("output_items")

    if not isinstance(input_items, dict):
        return False

    if not isinstance(output_items, dict):
        return False

    if input_items or output_items:
        return False

    if machine_type == "fabricator":

        if data.get("byproduct_count") != 0:
            return False

        byproduct_items = data.get("byproduct_items")

        if not isinstance(byproduct_items, dict):
            return False

        if byproduct_items:
            return False

    return True


def get_equipment(
    outpost,
    worker_status,
    get_component
):

    machines = []

    for machine_type in (
        "smelter",
        "fabricator",
        "fuel_assembler",
    ):

        try:

            buildings = outpost.buildings(machine_type)

            for building in buildings:

                machine_id = building.id

                if not building.powered:
                    continue

                if machine_id not in worker_status:
                    continue

                machine_entry = {
                    "id": machine_id,
                    "type": machine_type,
                    "object": None,
                }

                if machine_type in (
                    "fabricator",
                    "fuel_assembler",
                ):

                    try:
                        machine_entry["object"] = get_component(
                            machine_id
                        )

                    except Exception as error:

                        print(
                            "MACHINE COMPONENT ERROR:",
                            machine_type,
                            machine_id,
                            str(error)
                        )

                        continue

                    if machine_entry["object"] is None:
                        continue

                machines.append(machine_entry)

        except Exception as error:

            print(
                "EQUIPMENT SCAN ERROR:",
                machine_type,
                str(error)
            )

    return machines