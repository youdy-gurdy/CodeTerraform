# ==========================================
# WASTE MANAGER v1.0
#
# DESIGN:
# - Monitor assigned outpost inventory and dispose excess salt.
# - Detect one Waste Disposal Unit from the assigned outpost.
# - Validate disposal buffers and stop safely on unexpected items.
# - Retry disposal unit shutdown and recover enabled units.
# ==========================================

from storage.core.query import get_outpost_inventory_snapshot
from storage.logistics.transfer import execute_transfer


OUTPOST_ID = "outpost_4"

MONITORED_ITEMS = (
    "salt",
)

STOP_THRESHOLD = 0.90

CHECK_INTERVAL = 60

WASTE_ITEM_CAPACITY = 200

PROCESS_POLL_INTERVAL = 2
PROCESS_TIMEOUT = 300

DISABLE_RETRY_ATTEMPTS = 3
DISABLE_RETRY_INTERVAL = 2


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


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
            + str(len(matches))
        )

    return matches[0]


def get_outpost_inventory(outpost_id):

    snapshot = get_outpost_inventory_snapshot(
        outpost_id
    )

    if not isinstance(snapshot, dict):
        raise RuntimeError("INVALID_INVENTORY_SNAPSHOT")

    if not snapshot.get("success", False):
        raise RuntimeError(
            "INVENTORY_SNAPSHOT_FAILED: "
            + str(snapshot.get("errors", []))
        )

    if outpost_id not in snapshot.get(
        "discovered_outposts", []
    ):
        raise RuntimeError(
            "OUTPOST_NOT_FOUND_IN_SNAPSHOT: "
            + str(outpost_id)
        )

    equipment = snapshot.get("equipment", [])

    if not isinstance(equipment, list):
        raise RuntimeError("INVALID_EQUIPMENT_SNAPSHOT")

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

        if (
            total_capacity <= 0
            and entry.get("type") == "storage_bin"
        ):
            total_capacity = entry.get("capacity", 0)

        if total_capacity <= 0:
            continue

        matches.append({
            "id": entry.get("id"),
            "material": item_id,
            "count": total_count,
            "capacity": total_capacity,
            "space": max(0, total_capacity - total_count),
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


def get_input_buffer_count(waste_unit):

    total = 0

    for stack in waste_unit.input.stacks():
        total += stack.count

    return total


def validate_input_buffer(waste_unit, expected_item_id):

    for stack in waste_unit.input.stacks():

        if stack.count <= 0:
            continue

        if stack.id != expected_item_id:
            raise RuntimeError(
                "WASTE_BUFFER_UNEXPECTED_ITEM: "
                + str(stack.id)
            )

        if stack.properties is not None:
            raise RuntimeError(
                "WASTE_BUFFER_UNEXPECTED_PROPERTIES: "
                + str(stack.id)
            )


def wait_until_empty(waste_unit):

    elapsed = 0

    while True:

        buffer_count = get_input_buffer_count(
            waste_unit
        )

        if buffer_count <= 0:
            return True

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

        if elapsed >= PROCESS_TIMEOUT:
            raise RuntimeError(
                "WASTE_PROCESSING_TIMEOUT: "
                + str(buffer_count)
            )

        sleep(PROCESS_POLL_INTERVAL)
        elapsed += PROCESS_POLL_INTERVAL


def set_waste_mode(waste_unit):

    result = waste_unit.set_mode("items")

    if get_value(result, "status") != "ok":
        raise RuntimeError(
            "WASTE_MODE_CHANGE_FAILED: "
            + str(get_value(result, "message", ""))
        )

    if waste_unit.mode() != "items":
        raise RuntimeError("WASTE_MODE_NOT_ITEMS")


def enable_waste_unit(waste_unit):

    result = waste_unit.set_enabled(True)

    if get_value(result, "status") != "ok":
        raise RuntimeError(
            "WASTE_ENABLE_FAILED: "
            + str(get_value(result, "message", ""))
        )

    if not waste_unit.is_enabled():
        raise RuntimeError("WASTE_UNIT_NOT_ENABLED")


def disable_waste_unit(waste_unit):

    if not waste_unit.is_enabled():
        return True

    for attempt in range(DISABLE_RETRY_ATTEMPTS):

        result = waste_unit.set_enabled(False)

        if (
            get_value(result, "status") == "ok"
            and not waste_unit.is_enabled()
        ):
            print("WASTE_UNIT_DISABLED")
            return True

        print(
            "WASTE_DISABLE_RETRY:",
            attempt + 1,
            get_value(result, "message", "")
        )

        if attempt + 1 < DISABLE_RETRY_ATTEMPTS:
            sleep(DISABLE_RETRY_INTERVAL)

    raise RuntimeError(
        "WASTE_DISABLE_FAILED: "
        + str(waste_unit.id)
    )


def recover_waste_unit(waste_unit):

    if not waste_unit.is_enabled():
        return

    print(
        "WASTE_UNIT_RECOVERY:",
        waste_unit.id
    )

    disable_waste_unit(waste_unit)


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

        result = execute_transfer(
            source_id,
            waste_unit_id,
            item_id,
            batch,
            None
        )

        status = get_value(result, "status")

        if status != "completed":
            raise RuntimeError(
                "WASTE_TRANSFER_FAILED: "
                + str(result)
            )

        moved = get_value(result, "moved")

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

        if remaining > 0:

            waste_unit = get_component(
                waste_unit_id
            )

            if waste_unit is None:
                raise RuntimeError(
                    "WASTE_UNIT_NOT_FOUND: "
                    + waste_unit_id
                )

            wait_until_empty(waste_unit)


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

    waste_unit_id = waste_unit.id

    try:

        buffer_count = get_input_buffer_count(
            waste_unit
        )

        validate_input_buffer(
            waste_unit,
            item_id
        )

        current_mode = waste_unit.mode()

        if buffer_count > 0:

            if current_mode != "items":
                raise RuntimeError(
                    "WASTE_BUFFER_MODE_MISMATCH: "
                    + str(current_mode)
                )

        elif current_mode != "items":

            set_waste_mode(waste_unit)

        enable_waste_unit(waste_unit)

        wait_until_empty(waste_unit)

        transfer_excess(
            storage["id"],
            waste_unit_id,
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

        disable_waste_unit(waste_unit)


def run_once():

    print(
        "WASTE MANAGER CYCLE:",
        OUTPOST_ID
    )

    waste_unit = detect_waste_disposal_unit(
        OUTPOST_ID
    )

    recover_waste_unit(waste_unit)

    equipment = get_outpost_inventory(
        OUTPOST_ID
    )

    for item_id in MONITORED_ITEMS:

        process_item(
            item_id,
            equipment,
            waste_unit
        )


def main():

    print(
        "WASTE MANAGER STARTED:",
        OUTPOST_ID
    )

    while True:

        try:

            run_once()

        except Exception as error:

            print(
                "WASTE MANAGER ERROR:",
                str(error)
            )

        sleep(CHECK_INTERVAL)


main()