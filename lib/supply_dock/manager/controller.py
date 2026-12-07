# ==========================================
# SUPPLY DOCK MANAGER
# MANAGER CONTROLLER v1.9
#
# DESIGN:
# - Manage Supply Docks across configured outposts.
# - Select only orders with all required stock available.
# - Aggregate stock across all managed outposts.
# - Assign the same Earth order to every managed dock.
# - Process docks in configured outpost order.
# - Transfer local stock up to the remaining order quantity.
# - Account for shipped quantity and cargo across all docks.
# - Monitor shared order completion.
# - Recover existing dock orders after restart.
# - Pass all managed docks to transfer reconciliation.
# - Stop processing docks immediately after shared completion.
# ==========================================

from . import orders, inventory, planner, transfer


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
# AGGREGATE STOCK
# ==========================================

def get_aggregate_stock(outpost_ids):
    stock_inventory = inventory.get_inventory(outpost_ids)

    sources = inventory.get_available_transfer_sources(
        stock_inventory
    )

    totals = {}

    for source in sources:
        for stack in source.get("stacks", []):
            item_id = stack.get("item_id")
            count = stack.get("count", 0)

            if not item_id:
                continue

            if (
                not isinstance(count, int)
                or isinstance(count, bool)
                or count <= 0
            ):
                continue

            totals[item_id] = (
                totals.get(item_id, 0) + count
            )

    return totals


def order_has_all_required_stock(order, stock):
    required = orders.get_value(
        order,
        "requires",
        {}
    ) or {}

    shipped = orders.get_value(
        order,
        "shipped",
        {}
    ) or {}

    if not required:
        return False

    for item_id, required_quantity in required.items():

        if (
            not isinstance(required_quantity, int)
            or isinstance(required_quantity, bool)
            or required_quantity < 0
        ):
            return False

        shipped_quantity = shipped.get(item_id, 0)

        if (
            not isinstance(shipped_quantity, int)
            or isinstance(shipped_quantity, bool)
        ):
            shipped_quantity = 0

        remaining = max(
            0,
            required_quantity - shipped_quantity
        )

        available = stock.get(item_id, 0)

        if available < remaining:
            return False

    return True


def select_order_with_stock(
    orders_api,
    outpost_ids,
    priority_weekly,
    priority_campaign
):
    candidates = orders.collect_candidates(
        orders_api,
        priority_weekly,
        priority_campaign
    )

    if not candidates:
        return None

    stock = get_aggregate_stock(outpost_ids)

    for entry in candidates:
        order = entry["order"]
        order_id = orders.get_order_id(order)

        if not order_id:
            continue

        if not order_has_all_required_stock(order, stock):
            print(
                "ORDER SKIPPED - INSUFFICIENT STOCK:",
                order_id
            )
            continue

        print(
            "ORDER SELECTED - FULL STOCK AVAILABLE:",
            order_id
        )

        return order

    print("NO ORDER WITH FULL REQUIRED STOCK")
    return None


# ==========================================
# DOCK STATE
# ==========================================

def get_current_dock_order_id(dock):
    return transfer.get_current_dock_order_id(dock)


def dock_is_ready(dock):
    return (
        dock.current_order() is None
        and not dock.is_enabled()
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


def get_aggregate_dock_cargo(docks, order):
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

    if current_id == order_id:
        if not dock.is_enabled():
            if dock.total() > 0:
                print(
                    "DOCK DISABLED WITH CARGO:",
                    entry["dock_id"]
                )
                return False

        else:
            return True

    if current_id is not None:
        raise RuntimeError(
            "Dock already has another order: "
            + str(current_id)
        )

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


# ==========================================
# LOCAL TRANSFER
# ==========================================

def transfer_from_dock(
    order,
    entry,
    docks,
    orders_api,
    comms,
    settings,
    sleep_fn
):
    dock = entry["dock"]
    order_id = orders.get_order_id(order)

    if get_current_dock_order_id(dock) != order_id:
        return

    if not dock.is_enabled():
        return

    current_order = orders.find_order(
        orders_api,
        order_id
    )

    if current_order is None:
        raise RuntimeError(
            "Order disappeared during transfer planning: "
            + str(order_id)
        )

    current_inventory = inventory.get_inventory(
        [entry["outpost_id"]]
    )

    aggregate_cargo = get_aggregate_dock_cargo(
        docks,
        current_order
    )

    plan = planner.build_transfer_plan(
        current_order,
        current_inventory,
        dock,
        aggregate_cargo
    )

    if not plan:
        print(
            "NO LOCAL TRANSFER:",
            entry["outpost_id"]
        )
        return

    print(
        "LOCAL TRANSFER PLAN:",
        entry["outpost_id"],
        plan
    )

    accepted = transfer.execute_transfer_plan(
        order_id,
        plan,
        dock,
        docks,
        orders_api,
        comms,
        entry["transfer_channel"],
        entry["result_channel"],
        entry["pending_results"],
        settings["RESULT_TIMEOUT_CYCLES"],
        settings["POLL_INTERVAL"],
        sleep_fn,
        [entry["outpost_id"]]
    )

    if not accepted:
        print(
            "TRANSFER DEFERRED:",
            entry["outpost_id"]
        )


# ==========================================
# ORDER RECOVERY
# ==========================================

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

    for entry in docks:
        assign_order_to_dock(
            order,
            entry,
            settings,
            comms,
            sleep_fn
        )


# ==========================================
# MAIN
# ==========================================

def run(get_component_fn, sleep_fn, settings):
    outpost_ids = settings.get("OUTPOST_IDS")

    if not isinstance(outpost_ids, list) or not outpost_ids:
        raise RuntimeError(
            "OUTPOST_IDS must be a non-empty list"
        )

    normalized_ids = []

    for outpost_id in outpost_ids:
        if not isinstance(outpost_id, str) or not outpost_id:
            raise RuntimeError("Invalid OUTPOST_IDS entry")

        if outpost_id in normalized_ids:
            raise RuntimeError(
                "Duplicate outpost ID: " + str(outpost_id)
            )

        normalized_ids.append(outpost_id)

    settings = dict(settings)
    settings["OUTPOST_IDS"] = normalized_ids

    docks = []

    for outpost_id in normalized_ids:
        docks.append(
            discover_outpost_and_dock(
                get_component_fn,
                outpost_id
            )
        )

    orders_api = get_component_fn("orders")
    comms = get_component_fn("comms")

    if orders_api is None:
        raise RuntimeError("Orders component unavailable")

    if comms is None:
        raise RuntimeError("Signal Bus unavailable")

    print("=== SUPPLY DOCK MANAGER v1.9 ===")
    print("MANAGED OUTPOSTS:", normalized_ids)
    print("MANAGED DOCKS:", len(docks))
    print("FULL STOCK REQUIRED: ENABLED")
    print("ORDER SELECTION: PRIORITY ORDER")
    print("DOCK TRANSFER ORDER:", normalized_ids)
    print("AGGREGATE DOCK CARGO: ENABLED")
    print("SHARED ORDER RECHECK: ENABLED")
    print("STOP ON SHARED COMPLETION: ENABLED")

    cycle = 0
    active_order = None

    while True:
        cycle += 1

        try:
            active_id = get_active_order_id(docks)

            if active_id is not None:
                active_order = orders.find_order(
                    orders_api,
                    active_id
                )

                if active_order is None:
                    raise RuntimeError(
                        "Active dock order not found: "
                        + str(active_id)
                    )

            elif active_order is None:
                active_order = select_order_with_stock(
                    orders_api,
                    normalized_ids,
                    settings["PRIORITY_WEEKLY"],
                    settings["PRIORITY_CAMPAIGN"]
                )

                if active_order is None:
                    sleep_fn(settings["POLL_INTERVAL"])
                    continue

            order_id = orders.get_order_id(active_order)
            order_kind = orders.get_value(active_order, "kind")

            status = orders.get_order_status(
                orders_api,
                order_id,
                order_kind
            )

            print(
                "MANAGER CYCLE:",
                cycle,
                "ORDER:",
                order_id,
                "STATUS:",
                status
            )

            if status == "completed":
                print("SHARED ORDER COMPLETED:", order_id)
                active_order = None
                sleep_fn(settings["COMPLETION_POLL_INTERVAL"])
                continue

            if status == "expired":
                raise RuntimeError(
                    "Weekly order expired: " + str(order_id)
                )

            if status == "unknown":
                raise RuntimeError(
                    "Order disappeared: " + str(order_id)
                )

            recover_or_assign_order(
                active_order,
                docks,
                orders_api,
                comms,
                settings,
                sleep_fn
            )

            # Process docks sequentially in OUTPOST_IDS order.
            for entry in docks:
                transfer_from_dock(
                    active_order,
                    entry,
                    docks,
                    orders_api,
                    comms,
                    settings,
                    sleep_fn
                )

                # Check global completion after each dock.
                current_status = orders.get_order_status(
                    orders_api,
                    order_id,
                    order_kind
                )

                if current_status == "completed":
                    print(
                        "SHARED ORDER COMPLETED DURING DOCK PROCESSING:",
                        order_id
                    )
                    break

                if current_status != "active":
                    raise RuntimeError(
                        "Order status changed during dock processing: "
                        + str(current_status)
                    )

            sleep_fn(settings["COMPLETION_POLL_INTERVAL"])

        except Exception as error:
            print("=== MANAGER ERROR ===")
            print(error)
            print("MANAGER HALTED")
            raise
