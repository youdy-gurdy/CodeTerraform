# ==========================================
# SUPPLY DOCK MANAGER
# MANAGER CONTROLLER v2.0
#
# DESIGN:
# - Manage Supply Docks across configured outposts.
# - Delegate dock management to docks.py.
# - Select only orders with all required stock available.
# - Aggregate stock through inventory.py.
# - Reuse inventory snapshots within a manager cycle.
# - Process docks in configured outpost order.
# - Transfer local stock up to the remaining order quantity.
# - Account for shipped quantity and cargo across all docks.
# - Monitor shared order completion.
# - Stop processing docks immediately after shared completion.
# ==========================================

from . import orders, inventory, planner, transfer, docks


# ==========================================
# ORDER SELECTION
# ==========================================

def order_has_all_required_stock(order, stock):
    orders.validate_order_quantities(order)

    required = orders.get_value(
        order,
        "requires"
    )

    shipped = orders.get_value(
        order,
        "shipped",
        {}
    ) or {}

    for item_id, required_quantity in required.items():
        shipped_quantity = shipped.get(item_id, 0)

        remaining = max(
            0,
            required_quantity - shipped_quantity
        )

        available = stock.get(item_id, 0)

        if (
            not isinstance(available, int)
            or isinstance(available, bool)
            or available < 0
        ):
            raise RuntimeError(
                "Invalid aggregate inventory quantity: "
                + str(item_id)
            )

        if available < remaining:
            return False

    return True


def select_order_with_stock(
    orders_api,
    priority_weekly,
    priority_campaign,
    inventory_snapshot,
    candidates=None
):
    if candidates is None:
        candidates = orders.collect_candidates(
            orders_api,
            priority_weekly,
            priority_campaign
        )

    if not candidates:
        return None

    stock = inventory.get_aggregate_stock(
        inventory_snapshot
    )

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
# LOCAL TRANSFER
# ==========================================

def transfer_from_dock(
    order,
    entry,
    managed_docks,
    orders_api,
    comms,
    settings,
    sleep_fn,
    inventory_snapshot,
    planning_inventory_cache
):
    dock = entry["dock"]
    order_id = orders.get_order_id(order)

    if docks.get_current_dock_order_id(dock) != order_id:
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

    outpost_id = entry["outpost_id"]

    if inventory_snapshot is not None:
        local_inventory = inventory.get_inventory_for_outpost(
            inventory_snapshot,
            outpost_id
        )

    else:
        if outpost_id not in planning_inventory_cache:
            planning_inventory_cache[outpost_id] = (
                inventory.get_inventory([outpost_id])
            )

        local_inventory = inventory.get_inventory_for_outpost(
            planning_inventory_cache[outpost_id],
            outpost_id
        )

    aggregate_cargo = docks.get_aggregate_cargo(
        managed_docks,
        current_order
    )

    plan = planner.build_transfer_plan(
        current_order,
        local_inventory,
        dock,
        aggregate_cargo
    )

    if not plan:
        print(
            "NO LOCAL TRANSFER:",
            outpost_id
        )
        return

    print(
        "LOCAL TRANSFER PLAN:",
        outpost_id,
        plan
    )

    accepted = transfer.execute_transfer_plan(
        order_id,
        plan,
        dock,
        managed_docks,
        orders_api,
        comms,
        entry["transfer_channel"],
        entry["result_channel"],
        entry["pending_results"],
        settings["RESULT_TIMEOUT_CYCLES"],
        settings["POLL_INTERVAL"],
        sleep_fn,
        [outpost_id]
    )

    if not accepted:
        print(
            "TRANSFER DEFERRED:",
            outpost_id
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

    managed_docks = []

    for outpost_id in normalized_ids:
        managed_docks.append(
            docks.discover_outpost_and_dock(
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

    print("=== SUPPLY DOCK MANAGER v2.0 ===")
    print("MANAGED OUTPOSTS:", normalized_ids)
    print("MANAGED DOCKS:", len(managed_docks))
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
            # Inventory is scanned only when a new order
            # must be selected.
            cycle_inventory = None

            active_id = docks.get_active_order_id(
                managed_docks
            )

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
                candidates = orders.collect_candidates(
                    orders_api,
                    settings["PRIORITY_WEEKLY"],
                    settings["PRIORITY_CAMPAIGN"]
                )

                if not candidates:
                    sleep_fn(settings["POLL_INTERVAL"])
                    continue

                cycle_inventory = inventory.get_inventory(
                    normalized_ids
                )

                active_order = select_order_with_stock(
                    orders_api,
                    settings["PRIORITY_WEEKLY"],
                    settings["PRIORITY_CAMPAIGN"],
                    cycle_inventory,
                    candidates
                )

                if active_order is None:
                    sleep_fn(settings["POLL_INTERVAL"])
                    continue

            order_id = orders.get_order_id(active_order)
            order_kind = orders.get_value(active_order, "kind")

            orders.validate_order_quantities(active_order)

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

            docks.recover_or_assign_order(
                active_order,
                managed_docks,
                orders_api,
                comms,
                settings,
                sleep_fn
            )

            # Cache local planning scans for this cycle.
            # A selection snapshot takes precedence when available.
            planning_inventory_cache = {}

            # Process docks sequentially in OUTPOST_IDS order.
            for entry in managed_docks:
                transfer_from_dock(
                    active_order,
                    entry,
                    managed_docks,
                    orders_api,
                    comms,
                    settings,
                    sleep_fn,
                    cycle_inventory,
                    planning_inventory_cache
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
