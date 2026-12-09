# ==========================================
# SUPPLY DOCK MANAGER
# DOCK MANAGEMENT v1.1
#
# Handles dock discovery, assignment, and state.
# ==========================================
from . import orders, transfer


# ==========================================
# DOCK DISCOVERY
# ==========================================

def discover_outpost_and_dock(get_component_fn, outpost_id):
    outpost = get_component_fn(outpost_id)

    if outpost is None:
        raise RuntimeError(
            "Outpost unavailable: " + str(outpost_id)
        )

    dock_refs = outpost.buildings("supply_dock")

    if not dock_refs:
        raise RuntimeError(
            "Supply Dock not found in outpost: " + str(outpost_id)
        )

    if len(dock_refs) > 1:
        raise RuntimeError(
            "Multiple Supply Docks found in outpost: " + str(outpost_id)
        )

    dock_id = dock_refs[0].id

    if not isinstance(dock_id, str) or not dock_id:
        raise RuntimeError("Invalid Supply Dock ID")

    dock = get_component_fn(dock_id)

    if dock is None:
        raise RuntimeError(
            "Supply Dock component unavailable: " + dock_id
        )

    prefix = "supply_dock_"

    if not dock_id.startswith(prefix):
        raise RuntimeError(
            "Unsupported Supply Dock ID format: " + dock_id
        )

    dock_number = dock_id[len(prefix):]

    if not dock_number.isdigit():
        raise RuntimeError(
            "Invalid Supply Dock number: " + dock_id
        )

    channel_prefix = "supply.dock." + dock_number

    print("OUTPOST:", outpost_id)
    print("SUPPLY DOCK:", dock_id)

    return {
        "outpost_id": outpost_id,
        "dock_id": dock_id,
        "dock": dock,
        "assign_channel": channel_prefix + ".assign",
        "transfer_channel": channel_prefix + ".transfer",
        "result_channel": channel_prefix + ".result",
        "pending_results": []
    }


# ==========================================
# DOCK STATE
# ==========================================

def get_current_dock_order_id(dock):
    return transfer.get_current_dock_order_id(dock)


def dock_is_ready(dock):
    return (
        dock.current_order() is None
        and dock.total() == 0
    )


def get_active_order_id(docks):
    active_ids = []

    for entry in docks:
        current_id = get_current_dock_order_id(
            entry["dock"]
        )

        if current_id is None:
            continue

        if current_id not in active_ids:
            active_ids.append(current_id)

    if len(active_ids) > 1:
        raise RuntimeError(
            "Managed Supply Docks have different active orders: "
            + str(active_ids)
        )

    if active_ids:
        return active_ids[0]

    return None


def get_aggregate_cargo(docks, order):
    required = orders.get_value(
        order,
        "requires",
        {}
    ) or {}

    cargo = {}

    for item_id in required:
        total = 0

        for entry in docks:
            total += entry["dock"].count(item_id)

        cargo[item_id] = total

    return cargo


# ==========================================
# ORDER ASSIGNMENT
# ==========================================

def assign_order_to_dock(
    order,
    entry,
    settings,
    comms,
    sleep_fn
):
    dock = entry["dock"]
    order_id = orders.get_order_id(order)

    current_id = get_current_dock_order_id(dock)
    reactivate_existing_order = False

    if current_id == order_id:
        if not dock.is_enabled():
            if dock.total() > 0:
                print(
                    "DOCK DISABLED WITH CARGO:",
                    entry["dock_id"]
                )
                return False

            reactivate_existing_order = True

        else:
            return True

    elif current_id is not None:
        raise RuntimeError(
            "Dock already has another order: "
            + str(current_id)
        )

    if not reactivate_existing_order:
        if not dock_is_ready(dock):
            print("DOCK NOT READY:", entry["dock_id"])
            return False

    transfer.assign_order(
        order,
        dock,
        comms,
        entry["assign_channel"],
        entry["result_channel"],
        entry["pending_results"],
        settings["RESULT_TIMEOUT_CYCLES"],
        settings["POLL_INTERVAL"],
        sleep_fn
    )

    return True


def recover_or_assign_order(
    order,
    docks,
    orders_api,
    comms,
    settings,
    sleep_fn
):
    order_id = orders.get_order_id(order)

    for entry in docks:
        current_id = get_current_dock_order_id(
            entry["dock"]
        )

        if current_id is not None and current_id != order_id:
            raise RuntimeError(
                "Unexpected active order on dock "
                + entry["dock_id"]
            )

    all_assigned = True

    for entry in docks:
        assigned = assign_order_to_dock(
            order,
            entry,
            settings,
            comms,
            sleep_fn
        )

        if not assigned:
            all_assigned = False

    if not all_assigned:
        print(
            "WAITING FOR ALL DOCKS TO ACCEPT ORDER:",
            order_id
        )

    return all_assigned
