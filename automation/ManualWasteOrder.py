# ==========================================
# MANUAL WASTE ORDER v1.1
#
# DESIGN:
# - Execute one manually configured disposal order.
# - Support a fixed quantity or all available items.
# - Detect the local Waste Disposal Unit automatically.
# - Send commands through Signal Bus.
# - Transfer items through Storage Manager.
# - Verify each disposal batch before continuing.
# - Stop after the order is completed.
# ==========================================

from storage.core.query import get_outposts_snapshot


# ==========================================
# CONFIGURATION
# ==========================================

OUTPOST_ID = "outpost_home"

ITEM_ID = "salt"
QUANTITY = "ALL"

WASTE_ITEM_CAPACITY = 200

PROCESS_POLL_INTERVAL = 2
PROCESS_TIMEOUT = 300

COMMAND_TIMEOUT = 30
TRANSFER_COMMAND_TIMEOUT = 90


# ==========================================
# COMMUNICATION
# ==========================================

COMMAND_CHANNEL_PREFIX = "waste.command."
RESULT_CHANNEL_PREFIX = "waste.result."

comms = get_component("comms")

if comms is None:
    raise RuntimeError("Signal Bus unavailable")


request_sequence = 0
waste_unit = None


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def next_request_id():

    global request_sequence

    request_sequence += 1

    return (
        "manual-waste-order-"
        + waste_unit.id
        + "-"
        + str(request_sequence)
    )


def send_command(action, **kwargs):

    request_id = next_request_id()

    payload = {
        "request_id": request_id,
        "action": action,
    }

    payload.update(kwargs)

    result = comms.send(
        COMMAND_CHANNEL_PREFIX + waste_unit.id,
        payload
    )

    if get_value(result, "status") != "ok":
        raise RuntimeError(
            "WASTE_COMMAND_SEND_FAILED: "
            + str(get_value(result, "message", ""))
        )

    print(
        "MANUAL WASTE ORDER SENT:",
        action,
        "UNIT:",
        waste_unit.id,
        "REQUEST:",
        request_id
    )

    return request_id


def wait_for_result(request_id, timeout):

    elapsed = 0

    result_channel = (
        RESULT_CHANNEL_PREFIX
        + waste_unit.id
    )

    while elapsed <= timeout:

        while True:

            received = comms.receive(result_channel)

            if received is None:
                break

            packet = get_value(received, "packet")

            if packet is None:
                break

            value = get_value(packet, "value")

            if not isinstance(value, dict):
                continue

            if value.get("request_id") != request_id:
                continue

            return value

        sleep(PROCESS_POLL_INTERVAL)
        elapsed += PROCESS_POLL_INTERVAL

    raise RuntimeError(
        "WASTE_COMMAND_TIMEOUT: "
        + request_id
    )


def request_command(
    action,
    timeout=COMMAND_TIMEOUT,
    **kwargs
):

    request_id = send_command(
        action,
        **kwargs
    )

    result = wait_for_result(
        request_id,
        timeout
    )

    print(
        "MANUAL WASTE ORDER RESULT:",
        action,
        result
    )

    return result


# ==========================================
# WASTE DISPOSAL UNIT
# ==========================================

def is_waste_disposal_unit(equipment):

    return (
        hasattr(equipment, "input")
        and hasattr(equipment, "set_mode")
        and hasattr(equipment, "set_enabled")
        and hasattr(equipment, "is_enabled")
        and hasattr(equipment, "mode")
        and hasattr(equipment, "status")
        and hasattr(equipment, "item_throughput")
    )


def detect_waste_disposal_unit():

    outpost = get_component(OUTPOST_ID)

    if outpost is None:
        raise RuntimeError(
            "OUTPOST_NOT_FOUND: "
            + OUTPOST_ID
        )

    matches = []

    for ref in outpost.buildings():

        equipment = get_component(ref.id)

        if equipment is None:
            continue

        if is_waste_disposal_unit(equipment):
            matches.append(equipment)

    if len(matches) == 0:
        raise RuntimeError(
            "WASTE_DISPOSAL_UNIT_NOT_FOUND: "
            + OUTPOST_ID
        )

    if len(matches) > 1:
        raise RuntimeError(
            "MULTIPLE_WASTE_DISPOSAL_UNITS: "
            + OUTPOST_ID
            + " COUNT: "
            + str(len(matches))
        )

    detected = matches[0]

    print(
        "WASTE DISPOSAL UNIT DETECTED:",
        detected.id
    )

    return detected


def inspect_input_buffer():

    total = 0
    item_ids = set()

    for stack in waste_unit.input.stacks():

        if stack.count <= 0:
            continue

        if stack.properties is not None:
            raise RuntimeError(
                "WASTE_BUFFER_UNEXPECTED_PROPERTIES: "
                + str(stack.id)
            )

        total += stack.count
        item_ids.add(stack.id)

    if len(item_ids) > 1:
        raise RuntimeError(
            "WASTE_BUFFER_MULTIPLE_ITEMS: "
            + str(item_ids)
        )

    if total <= 0:
        return 0, None

    return total, next(iter(item_ids))


# ==========================================
# INVENTORY
# ==========================================

def get_source_storage():

    snapshot = get_outposts_snapshot(
        [OUTPOST_ID]
    )

    if not isinstance(snapshot, dict):
        raise RuntimeError(
            "INVALID_INVENTORY_SNAPSHOT"
        )

    if not snapshot.get("success", False):
        raise RuntimeError(
            "INVENTORY_SNAPSHOT_FAILED: "
            + str(snapshot.get("errors", []))
        )

    if OUTPOST_ID not in snapshot.get(
        "scanned_outposts", []
    ):
        raise RuntimeError(
            "OUTPOST_NOT_FOUND_IN_SNAPSHOT: "
            + OUTPOST_ID
        )

    matches = []

    for entry in snapshot.get("equipment", []):

        if not isinstance(entry, dict):
            continue

        if entry.get("outpost_id") != OUTPOST_ID:
            continue

        if entry.get("type") != "warehouse":
            continue

        count = 0

        for stack in entry.get("stacks", []):

            if stack.get("item_id") != ITEM_ID:
                continue

            if stack.get("properties") is not None:
                continue

            count += stack.get("count", 0)

        if count <= 0:
            continue

        matches.append({
            "id": entry.get("id"),
            "count": count,
        })

    if len(matches) > 1:
        raise RuntimeError(
            "DUPLICATE_STORAGE_LOCATION: "
            + ITEM_ID
        )

    if not matches:
        raise RuntimeError(
            "WASTE_SOURCE_ITEM_NOT_FOUND: "
            + ITEM_ID
        )

    if not matches[0]["id"]:
        raise RuntimeError(
            "WASTE_SOURCE_ID_MISSING"
        )

    return matches[0]


# ==========================================
# PROCESSING
# ==========================================

def get_input_buffer_count():

    total = 0

    for stack in waste_unit.input.stacks():
        total += stack.count

    return total


def wait_until_empty():

    elapsed = 0

    while True:

        buffer_count = get_input_buffer_count()

        if not waste_unit.is_enabled():
            raise RuntimeError(
                "WASTE_UNIT_DISABLED_DURING_PROCESSING"
            )

        status = waste_unit.status()

        if status == "no_power":
            raise RuntimeError(
                "WASTE_UNIT_NO_POWER"
            )

        if status == "disabled":
            raise RuntimeError(
                "WASTE_UNIT_DISABLED_DURING_PROCESSING"
            )

        if status not in ("idle", "processing"):
            raise RuntimeError(
                "WASTE_UNIT_UNKNOWN_STATUS: "
                + str(status)
            )

        if buffer_count <= 0 and status == "idle":
            return True

        if elapsed >= PROCESS_TIMEOUT:
            raise RuntimeError(
                "WASTE_PROCESSING_TIMEOUT: "
                + str(buffer_count)
                + " STATUS: "
                + str(status)
            )

        sleep(PROCESS_POLL_INTERVAL)
        elapsed += PROCESS_POLL_INTERVAL


def start_waste_unit():

    result = request_command(
        "start",
        mode="items"
    )

    if result.get("status") != "started":
        raise RuntimeError(
            "WASTE_START_FAILED: "
            + str(result)
        )

    if not result.get("enabled"):
        raise RuntimeError(
            "WASTE_UNIT_ENABLE_NOT_VERIFIED"
        )

    if result.get("mode") != "items":
        raise RuntimeError(
            "WASTE_UNIT_MODE_NOT_VERIFIED"
        )


def stop_waste_unit_if_safe():

    if not waste_unit.is_enabled():
        return True

    if waste_unit.status() == "processing":

        print(
            "WASTE_STOP_DEFERRED_PROCESSING:",
            waste_unit.id
        )

        return False

    result = request_command("stop")

    if (
        result.get("status") != "stopped"
        or result.get("enabled")
    ):
        raise RuntimeError(
            "WASTE_STOP_FAILED: "
            + str(result)
        )

    return True


def transfer_batch(source_id, quantity):

    result = request_command(
        "transfer",
        timeout=TRANSFER_COMMAND_TIMEOUT,
        source_id=source_id,
        item_id=ITEM_ID,
        quantity=quantity,
        properties=None
    )

    transfer_result = result.get(
        "transfer_result",
        {}
    )

    if (
        result.get("status") != "completed"
        or not transfer_result.get("success")
        or transfer_result.get("moved") != quantity
    ):
        raise RuntimeError(
            "WASTE_TRANSFER_FAILED: "
            + str(transfer_result)
        )

    print(
        "WASTE BATCH TRANSFERRED:",
        ITEM_ID,
        quantity
    )


# ==========================================
# ORDER
# ==========================================

def validate_configuration():

    if not isinstance(OUTPOST_ID, str) or not OUTPOST_ID:
        raise RuntimeError("INVALID_OUTPOST_ID")

    if not isinstance(ITEM_ID, str) or not ITEM_ID:
        raise RuntimeError("INVALID_ITEM_ID")

    if (
        QUANTITY != "ALL"
        and (
            not isinstance(QUANTITY, int)
            or isinstance(QUANTITY, bool)
            or QUANTITY <= 0
        )
    ):
        raise RuntimeError("INVALID_QUANTITY")

    if (
        not isinstance(WASTE_ITEM_CAPACITY, int)
        or isinstance(WASTE_ITEM_CAPACITY, bool)
        or WASTE_ITEM_CAPACITY <= 0
    ):
        raise RuntimeError("INVALID_WASTE_ITEM_CAPACITY")


def run_order():

    global waste_unit

    validate_configuration()

    print(
        "=== MANUAL WASTE ORDER v1.1 ===",
        "OUTPOST:",
        OUTPOST_ID,
        "ITEM:",
        ITEM_ID,
        "QUANTITY:",
        QUANTITY
    )

    waste_unit = detect_waste_disposal_unit()

    if waste_unit.is_enabled():
        raise RuntimeError(
            "WASTE_UNIT_ALREADY_ENABLED"
        )

    buffer_count, buffer_item_id = inspect_input_buffer()

    if buffer_count > 0:
        raise RuntimeError(
            "WASTE_BUFFER_NOT_EMPTY: "
            + str(buffer_item_id)
            + " COUNT: "
            + str(buffer_count)
        )

    source = get_source_storage()

    if QUANTITY == "ALL":
        order_quantity = source["count"]
    else:
        order_quantity = QUANTITY

    if source["count"] < order_quantity:
        raise RuntimeError(
            "WASTE_INSUFFICIENT_STOCK: "
            + str(source["count"])
            + " REQUIRED: "
            + str(order_quantity)
        )

    if order_quantity <= 0:
        raise RuntimeError(
            "WASTE_NO_ITEMS_TO_DISPOSE"
        )

    print(
        "WASTE ORDER SOURCE:",
        source["id"],
        "AVAILABLE:",
        source["count"],
        "ORDER:",
        order_quantity
    )

    if waste_unit.mode() != "items":
        print(
            "WASTE_UNIT_MODE:",
            waste_unit.mode(),
            "Will be changed to items."
        )

    remaining = order_quantity
    started = False

    try:

        start_waste_unit()
        started = True

        while remaining > 0:

            batch = min(
                remaining,
                WASTE_ITEM_CAPACITY
            )

            transfer_batch(
                source["id"],
                batch
            )

            wait_until_empty()

            remaining -= batch

            print(
                "MANUAL WASTE ORDER PROGRESS:",
                order_quantity - remaining,
                "/",
                order_quantity
            )

        wait_until_empty()

        print(
            "MANUAL WASTE ORDER COMPLETED:",
            ITEM_ID,
            order_quantity
        )

    finally:

        if started:
            stop_waste_unit_if_safe()


# ==========================================
# MAIN
# ==========================================

try:

    run_order()

except Exception as error:

    print(
        "MANUAL WASTE ORDER FAILED:",
        str(error)
    )