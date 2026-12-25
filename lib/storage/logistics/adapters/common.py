
# ==========================================
# STORAGE MANAGER
# TRANSFER ADAPTERS - COMMON
# ==========================================

SMELTER_INPUT_CAPACITY = 50

INPUT_BUSY_MAX_WAIT = 60
INPUT_BUSY_RETRY_INTERVAL = 2

BATTERY_ITEM_IDS = (
    "portable_battery",
    "large_portable_battery",
)

DRONE_STATION_CAPACITIES = {
    "drone_station": 50,
    "drone_station_medium": 100,
    "drone_station_large": 200,
}


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_stack_properties(stack):

    return getattr(stack, "properties", None)


def stack_matches(stack, item_id, properties):

    if stack.id != item_id:
        return False

    if properties is None:
        return True

    return get_stack_properties(stack) == properties


def get_item_count(container, item_id, properties=None):

    total = 0

    for stack in container.stacks():

        if stack_matches(stack, item_id, properties):
            total += stack.count

    return total


def get_source_count(source, item_id, properties=None):

    if hasattr(source, "cargo"):

        return get_item_count(
            source.cargo,
            item_id,
            properties
        )

    if hasattr(source, "stacks"):

        return get_item_count(
            source,
            item_id,
            properties
        )

    return source.count(item_id)


def get_destination_count(
    destination,
    item_id,
    properties=None
):

    if hasattr(destination, "cargo"):

        return get_item_count(
            destination.cargo,
            item_id,
            properties
        )

    if hasattr(destination, "stacks"):

        return get_item_count(
            destination,
            item_id,
            properties
        )

    return destination.count(item_id)


def is_battery_charger(equipment):

    return (
        hasattr(equipment, "slots")
        and hasattr(equipment, "charge")
        and hasattr(equipment, "get_slot_count")
        and hasattr(equipment, "get_bay_count")
        and hasattr(equipment, "input")
        and hasattr(equipment, "output")
    )


def is_battery_item(item_id):

    return item_id in BATTERY_ITEM_IDS


def get_empty_charger_slots(charger):

    empty_slots = 0

    for slot in charger.slots():

        item_id = get_value(slot, "item_id", "")

        if not item_id:
            empty_slots += 1

    return empty_slots


def is_drone_cargo(equipment):

    cargo = getattr(equipment, "cargo", None)

    if cargo is None:
        return False

    return (
        callable(getattr(cargo, "contents", None))
        and callable(getattr(cargo, "capacity", None))
        and callable(getattr(cargo, "space_for", None))
        and callable(getattr(cargo, "load", None))
        and callable(getattr(cargo, "unload", None))
        and callable(getattr(equipment, "current_station", None))
        and callable(getattr(equipment, "is_plated", None))
    )


def is_drone_docked_at_outpost(drone, outpost):

    try:

        if outpost is None:
            return False

        if not is_drone_cargo(drone):
            return False

        if not drone.is_plated():
            return False

        station_id = drone.current_station()

        if not isinstance(station_id, str) or not station_id:
            return False

        station = get_component(station_id)

        if station is None:
            return False

        station_outpost = getattr(station, "outpost", None)

        if station_outpost is None:
            return False

        outpost_id = getattr(outpost, "id", None)
        station_outpost_id = getattr(station_outpost, "id", None)

        if not outpost_id or not station_outpost_id:
            return False

        return station_outpost_id == outpost_id

    except Exception:

        return False


def transfer_input(
    input_slot,
    source_id,
    item_id,
    quantity,
    properties=None
):

    connection = input_slot.connect(source_id)

    if connection.status != "ok":
        return None, connection

    connected_id = input_slot.connected_id()

    if connected_id != source_id:
        return None, connection

    remaining = quantity
    elapsed = 0
    last_result = None

    while remaining > 0:

        result = input_slot.take(
            item_id,
            remaining,
            properties,
            "exact"
        )

        last_result = result

        status = result.status
        moved = result.moved

        if status == "busy":

            if elapsed >= INPUT_BUSY_MAX_WAIT:
                return result, connection

            wait_time = min(
                INPUT_BUSY_RETRY_INTERVAL,
                INPUT_BUSY_MAX_WAIT - elapsed
            )

            sleep(wait_time)
            elapsed += wait_time

            continue

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved < 0
            or moved > remaining
        ):
            return result, connection

        remaining -= moved

        if status == "ok":
            return result, connection

        if status == "partial":
            return result, connection

        return result, connection

    return last_result, connection
