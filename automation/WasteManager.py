
# ==========================================
# WASTE MANAGER v1.2
#
# DESIGN:
# - Manage multiple outposts and their assigned items.
# - Detect one Waste Disposal Unit per outpost.
# - Dispose excess items through Storage Manager.
# - Recover interrupted disposal from the local input buffer.
# - Continue managing other outposts if one outpost fails.
# ==========================================

from storage.core.query import get_outposts_snapshot


# ==========================================
# CONFIGURATION
# ==========================================

MANAGED_ITEMS = {
    "outpost_home": [
        "salt",
    ],
    "outpost_10": [
        "tar",
    ],
    "outpost_17": [
        "tar",
    ],
    "outpost_12": [
        "sea_algae",
        "tide_moss",
        "shore_lichen",
        "brine_plankton",
        "salt_crust",
        "coral_fungus",  
    ],
    "outpost_13": [
        "stone_lichen",
        "crystal_spores",
        "deep_algae",
        "stone_mat",
        "cave_fungus",
        "cave_moss,"
    ],
    "outpost_14": [
        "vent_algae",
        "steam_moss",
        "heat_lichen",
        "hot_spores",
        "heat_crust",
        "vent_fungus",
    ],
    "outpost_15": [
        "ice_algae",
        "snow_moss",
        "frost_lichen",
        "cold_spores",
        "ice_crust",
        "frost_fungus",
    ],
    "outpost_16": [
        "sulfur_moss",
        "cinder_lichen",
        "ash_spores",
        "lava_algae",
        "magma_crust",
        "black_fungus",
    ],
}

STOP_THRESHOLD = 0.90

CHECK_INTERVAL = 60

WASTE_ITEM_CAPACITY = 200

PROCESS_POLL_INTERVAL = 2
PROCESS_TIMEOUT = 300

COMMAND_TIMEOUT = 30
TRANSFER_COMMAND_TIMEOUT = 90

DISABLE_RETRY_ATTEMPTS = 3
DISABLE_RETRY_INTERVAL = 2


# ==========================================
# COMMUNICATION
# ==========================================

COMMAND_CHANNEL_PREFIX = "waste.command."
RESULT_CHANNEL_PREFIX = "waste.result."


comms = get_component("comms")

if comms is None:
    raise RuntimeError("Signal Bus unavailable")


request_sequence = 0


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def next_request_id(waste_unit_id):

    global request_sequence

    request_sequence += 1

    return (
        "waste-"
        + waste_unit_id
        + "-"
        + str(request_sequence)
    )


def get_command_channel(waste_unit_id):

    return (
        COMMAND_CHANNEL_PREFIX
        + waste_unit_id
    )


def get_result_channel(waste_unit_id):

    return (
        RESULT_CHANNEL_PREFIX
        + waste_unit_id
    )


def send_command(
    waste_unit_id,
    action,
    **kwargs
):

    request_id = next_request_id(
        waste_unit_id
    )

    payload = {
        "request_id": request_id,
        "action": action,
    }

    payload.update(kwargs)

    result = comms.send(
        get_command_channel(waste_unit_id),
        payload
    )

    if get_value(result, "status") != "ok":
        raise RuntimeError(
            "WASTE_COMMAND_SEND_FAILED: "
            + str(get_value(result, "message", ""))
        )

    print(
        "WASTE COMMAND SENT:",
        action,
        "UNIT:",
        waste_unit_id,
        "REQUEST:",
        request_id
    )

    return request_id


def wait_for_result(
    waste_unit_id,
    request_id,
    timeout=COMMAND_TIMEOUT
):

    elapsed = 0

    result_channel = get_result_channel(
        waste_unit_id
    )

    while elapsed <= timeout:

        while True:

            received = comms.receive(
                result_channel
            )

            if received is None:
                break

            packet = get_value(
                received,
                "packet"
            )

            if packet is None:
                break

            value = get_value(
                packet,
                "value"
            )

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
    waste_unit_id,
    action,
    timeout=COMMAND_TIMEOUT,
    **kwargs
):

    request_id = send_command(
        waste_unit_id,
        action,
        **kwargs
    )

    result = wait_for_result(
        waste_unit_id,
        request_id,
        timeout
    )

    print(
        "WASTE COMMAND RESULT:",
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


def detect_waste_disposal_unit(outpost_id):

    outpost = get_component(outpost_id)

    if outpost is None:
        raise RuntimeError(
            "OUTPOST_NOT_FOUND: " + str(outpost_id)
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
            + str(outpost_id)
        )

    if len(matches) > 1:
        raise RuntimeError(
            "MULTIPLE_WASTE_DISPOSAL_UNITS: "
            + str(outpost_id)
            + " COUNT: "
            + str(len(matches))
        )

    return matches[0]


# ==========================================
# INVENTORY
# ==========================================

def get_outpost_inventory(outpost_id):

    snapshot = get_outposts_snapshot(
        [outpost_id]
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

    if outpost_id not in snapshot.get(
        "scanned_outposts", []
    ):
        raise RuntimeError(
            "OUTPOST_NOT_FOUND_IN_SNAPSHOT: "
            + str(outpost_id)
        )

    equipment = snapshot.get("equipment", [])

    if not isinstance(equipment, list):
        raise RuntimeError(
            "INVALID_EQUIPMENT_SNAPSHOT"
        )

    outpost_equipment = []

    for entry in equipment:

        if not isinstance(entry, dict):
            continue

        if entry.get("outpost_id") != outpost_id:
            continue

        outpost_equipment.append(entry)

    return outpost_equipment


def get_item_storage(item_id, equipment):

    matches = []

    for entry in equipment:

        total_count = 0
        total_capacity = 0
        found_item = False

        for stack in entry.get("stacks", []):

            if stack.get("item_id") != item_id:
                continue

            if stack.get("properties") is not None:
                continue

            found_item = True

            total_count += stack.get("count", 0)
            total_capacity += stack.get("capacity", 0)

        if not found_item:
            continue

        if total_capacity <= 0:
            continue

        matches.append({
            "id": entry.get("id"),
            "material": item_id,
            "count": total_count,
            "capacity": total_capacity,
            "space": max(
                0,
                total_capacity - total_count
            ),
            "equipment_type": entry.get("type"),
        })

    if len(matches) > 1:
        raise RuntimeError(
            "DUPLICATE_STORAGE_LOCATION: "
            + item_id
        )

    if not matches:
        return None

    return matches[0]


# ==========================================
# INPUT BUFFER
# ==========================================

def get_input_buffer_count(waste_unit):

    total = 0

    for stack in waste_unit.input.stacks():
        total += stack.count

    return total


def inspect_input_buffer(waste_unit):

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
# PROCESSING
# ==========================================

def wait_until_empty(waste_unit):

    elapsed = 0

    while True:

        buffer_count = get_input_buffer_count(
            waste_unit
        )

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


def start_waste_unit(waste_unit):

    result = request_command(
        waste_unit.id,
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

    print(
        "WASTE_UNIT_ENABLED:",
        waste_unit.id,
        "MODE:",
        result.get("mode")
    )


def stop_waste_unit(waste_unit):

    last_error = None

    for attempt in range(DISABLE_RETRY_ATTEMPTS):

        try:

            result = request_command(
                waste_unit.id,
                "stop"
            )

            if (
                result.get("status") == "stopped"
                and not result.get("enabled")
            ):

                print(
                    "WASTE_UNIT_DISABLED:",
                    waste_unit.id
                )

                return True

            last_error = str(result)

        except Exception as error:

            last_error = str(error)

        print(
            "WASTE_DISABLE_RETRY:",
            attempt + 1,
            last_error
        )

        if attempt + 1 < DISABLE_RETRY_ATTEMPTS:
            sleep(DISABLE_RETRY_INTERVAL)

    raise RuntimeError(
        "WASTE_DISABLE_FAILED: "
        + str(last_error)
    )


def stop_waste_unit_if_safe(waste_unit):

    if not waste_unit.is_enabled():
        return True

    status = waste_unit.status()

    if status == "processing":

        print(
            "WASTE_STOP_DEFERRED_PROCESSING:",
            waste_unit.id,
            "BUFFER:",
            get_input_buffer_count(waste_unit)
        )

        return False

    return stop_waste_unit(waste_unit)


# ==========================================
# RECOVERY
# ==========================================

def recover_waste_unit(
    waste_unit,
    managed_items
):

    buffer_count, buffer_item_id = inspect_input_buffer(
        waste_unit
    )

    if buffer_count <= 0:

        if not waste_unit.is_enabled():
            return

        if waste_unit.mode() != "items":
            raise RuntimeError(
                "WASTE_RECOVERY_MODE_MISMATCH: "
                + str(waste_unit.mode())
            )

        print(
            "WASTE_RECOVERY_WAITING_FOR_IDLE:",
            waste_unit.id
        )

        try:
            wait_until_empty(waste_unit)

        finally:
            stop_waste_unit_if_safe(waste_unit)

        return

    if buffer_item_id not in managed_items:
        raise RuntimeError(
            "WASTE_RECOVERY_UNMANAGED_ITEM: "
            + str(buffer_item_id)
        )

    if waste_unit.mode() != "items":
        raise RuntimeError(
            "WASTE_RECOVERY_MODE_MISMATCH: "
            + str(waste_unit.mode())
        )

    print(
        "WASTE_RECOVERY_BUFFER_FOUND:",
        "ITEM:",
        buffer_item_id,
        "COUNT:",
        buffer_count
    )

    try:

        if not waste_unit.is_enabled():
            start_waste_unit(waste_unit)

        wait_until_empty(waste_unit)

        print(
            "WASTE_RECOVERY_COMPLETED:",
            buffer_item_id,
            buffer_count
        )

    finally:

        stop_waste_unit_if_safe(waste_unit)


# ==========================================
# TRANSFER
# ==========================================

def transfer_excess(
    source_id,
    waste_unit_id,
    item_id,
    quantity
):

    remaining = quantity

    while remaining > 0:

        batch = min(
            remaining,
            WASTE_ITEM_CAPACITY
        )

        result = request_command(
            waste_unit_id,
            "transfer",
            timeout=TRANSFER_COMMAND_TIMEOUT,
            source_id=source_id,
            item_id=item_id,
            quantity=batch,
            properties=None
        )

        transfer_result = result.get(
            "transfer_result",
            {}
        )

        if (
            result.get("status") != "completed"
            or not transfer_result.get("success")
        ):

            raise RuntimeError(
                "WASTE_TRANSFER_FAILED: "
                + str(transfer_result)
            )

        moved = transfer_result.get("moved")

        if moved != batch:
            raise RuntimeError(
                "WASTE_TRANSFER_AMOUNT_MISMATCH: "
                + str(moved)
            )

        remaining -= moved

        print(
            "WASTE_TRANSFER_COMPLETED:",
            item_id,
            moved,
            "REMAINING:",
            remaining
        )

        waste_unit = get_component(
            waste_unit_id
        )

        if waste_unit is None:
            raise RuntimeError(
                "WASTE_UNIT_NOT_FOUND: "
                + waste_unit_id
            )

        wait_until_empty(waste_unit)


# ==========================================
# ITEM PROCESSING
# ==========================================

def process_item(
    item_id,
    equipment,
    waste_unit
):

    storage = get_item_storage(
        item_id,
        equipment
    )

    if storage is None:
        print(
            "WASTE_ITEM_STORAGE_NOT_FOUND:",
            item_id
        )
        return

    if storage["equipment_type"] != "warehouse":
        raise RuntimeError(
            "UNSUPPORTED_WASTE_SOURCE: "
            + str(storage["equipment_type"])
        )

    count = storage["count"]
    capacity = storage["capacity"]

    if capacity <= 0:
        raise RuntimeError(
            "INVALID_ITEM_CAPACITY: "
            + item_id
        )

    fill = count / capacity

    target_count = int(
        capacity * STOP_THRESHOLD
    )

    excess = max(
        0,
        count - target_count
    )

    print(
        "WASTE_CHECK:",
        item_id,
        "COUNT:",
        count,
        "CAPACITY:",
        capacity,
        "FILL:",
        round(fill * 100, 2),
        "TARGET:",
        target_count,
        "EXCESS:",
        excess
    )

    if fill <= STOP_THRESHOLD:
        return

    if excess <= 0:
        return

    if not storage["id"]:
        raise RuntimeError(
            "WASTE_SOURCE_ID_MISSING: "
            + item_id
        )

    if waste_unit.is_enabled():
        raise RuntimeError(
            "WASTE_UNIT_ALREADY_ENABLED"
        )

    buffer_count, buffer_item_id = inspect_input_buffer(
        waste_unit
    )

    if buffer_count > 0:
        raise RuntimeError(
            "WASTE_BUFFER_NOT_EMPTY: "
            + str(buffer_item_id)
        )

    try:

        start_waste_unit(waste_unit)

        transfer_excess(
            storage["id"],
            waste_unit.id,
            item_id,
            excess
        )

        wait_until_empty(waste_unit)

        print(
            "WASTE_DISPOSAL_COMPLETED:",
            item_id,
            excess
        )

    finally:

        stop_waste_unit_if_safe(waste_unit)


# ==========================================
# OUTPOST PROCESSING
# ==========================================

def run_outpost(
    outpost_id,
    managed_items
):

    print(
        "WASTE OUTPOST START:",
        outpost_id,
        "ITEMS:",
        managed_items
    )

    waste_unit = detect_waste_disposal_unit(
        outpost_id
    )

    recover_waste_unit(
        waste_unit,
        managed_items
    )

    equipment = get_outpost_inventory(
        outpost_id
    )

    for item_id in managed_items:

        print(
            "WASTE ITEM CHECK:",
            outpost_id,
            item_id
        )

        process_item(
            item_id,
            equipment,
            waste_unit
        )

    print(
        "WASTE OUTPOST COMPLETED:",
        outpost_id
    )


# ==========================================
# MAIN
# ==========================================

def validate_configuration():

    if not isinstance(MANAGED_ITEMS, dict):
        raise RuntimeError(
            "INVALID_MANAGED_ITEMS_CONFIGURATION"
        )

    if not MANAGED_ITEMS:
        raise RuntimeError(
            "NO_MANAGED_OUTPOSTS_CONFIGURED"
        )

    for outpost_id, items in MANAGED_ITEMS.items():

        if not isinstance(outpost_id, str) or not outpost_id:
            raise RuntimeError(
                "INVALID_OUTPOST_ID"
            )

        if not isinstance(items, (list, tuple)):
            raise RuntimeError(
                "INVALID_MANAGED_ITEM_LIST: "
                + outpost_id
            )

        if not items:
            raise RuntimeError(
                "EMPTY_MANAGED_ITEM_LIST: "
                + outpost_id
            )

        for item_id in items:

            if not isinstance(item_id, str) or not item_id:
                raise RuntimeError(
                    "INVALID_ITEM_ID: "
                    + outpost_id
                )


def run_once():

    print("WASTE MANAGER CYCLE START")

    for outpost_id, managed_items in MANAGED_ITEMS.items():

        try:

            run_outpost(
                outpost_id,
                managed_items
            )

        except Exception as error:

            print(
                "WASTE OUTPOST ERROR:",
                outpost_id,
                str(error)
            )

    print("WASTE MANAGER CYCLE COMPLETED")


def main():

    validate_configuration()

    print(
        "WASTE MANAGER STARTED:",
        MANAGED_ITEMS
    )

    while True:

        run_once()

        sleep(CHECK_INTERVAL)


main()
