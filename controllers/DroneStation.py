# ==========================================
# DRONE STATION
# AUTOMATIC STORAGE DELIVERY v1.0
#
# DESIGN:
# - Monitor the local Drone Station output.
# - Automatically deliver available stock to Warehouses.
# - Resolve destinations through Storage Manager.
# - Never include Depot stock in Inventory snapshots.
# - Retry items that could not be delivered.
# ==========================================

from storage.logistics.transfer import execute_transfer_auto


CHECK_INTERVAL = 5


def set_station_status(message, level="info"):

    try:
        self.set_status(message, level)
    except Exception:
        pass


def get_stack_value(stack, key, default=None):

    try:
        return getattr(stack, key)
    except Exception:
        return default


def deliver_stack(station, stack):

    item_id = get_stack_value(stack, "id")
    quantity = get_stack_value(stack, "count", 0)
    properties = get_stack_value(stack, "properties")

    if not isinstance(item_id, str) or not item_id:
        return None

    if not isinstance(quantity, int) or quantity <= 0:
        return None

    # Items with custom properties are not supported.
    if properties is not None:
        return None

    return execute_transfer_auto(
        source_id=station.id,
        item_id=item_id,
        quantity=quantity,
        properties=None
    )


def process_station(station, last_failures):

    try:
        stacks = station.output.stacks()

    except Exception as error:

        set_station_status(
            "Failed to read Depot stock",
            "error"
        )

        print(
            "DRONE STATION STOCK ERROR:",
            str(error)
        )

        return

    for stack in stacks:

        item_id = get_stack_value(stack, "id")
        quantity = get_stack_value(stack, "count", 0)
        properties = get_stack_value(stack, "properties")

        if not isinstance(quantity, int) or quantity <= 0:
            continue

        if not isinstance(item_id, str) or not item_id:
            continue

        if properties is not None:
            continue

        try:

            result = deliver_stack(
                station,
                stack
            )

            if result is None:
                continue

            success = result.get("success", False)
            moved = result.get("moved", 0) or 0

            if success and moved > 0:

                last_failures.pop(item_id, None)

                print(
                    "DRONE STATION DELIVERY:",
                    item_id,
                    "MOVED:",
                    moved,
                    "DESTINATION:",
                    result.get("destination_id")
                )

                set_station_status(
                    "Delivered {} units of {}".format(
                        moved,
                        item_id
                    )
                )

            else:

                failure_status = result.get(
                    "status",
                    "transfer_failed"
                )

                failure_message = result.get(
                    "message",
                    ""
                )

                failure_key = (
                    failure_status,
                    failure_message
                )

                if last_failures.get(item_id) != failure_key:

                    print(
                        "DRONE STATION DELIVERY FAILED:",
                        item_id,
                        "STATUS:",
                        failure_status,
                        "MESSAGE:",
                        failure_message
                    )

                    last_failures[item_id] = failure_key

                set_station_status(
                    "Delivery pending: {}".format(item_id),
                    "warn"
                )

        except Exception as error:

            failure_key = (
                "exception",
                str(error)
            )

            if last_failures.get(item_id) != failure_key:

                print(
                    "DRONE STATION DELIVERY ERROR:",
                    item_id,
                    str(error)
                )

                last_failures[item_id] = failure_key

            set_station_status(
                "Delivery error: {}".format(item_id),
                "warn"
            )


def run():

    station = self
    last_failures = {}

    print(
        "DRONE STATION DELIVERY START:",
        station.id
    )

    set_station_status(
        "Automatic storage delivery started"
    )

    while True:

        try:

            process_station(
                station,
                last_failures
            )

        except Exception as error:

            print(
                "DRONE STATION CYCLE ERROR:",
                str(error)
            )

            set_station_status(
                "Delivery cycle error",
                "error"
            )

        sleep(CHECK_INTERVAL)


run()