# ==========================================
# SUPPLY DOCK MANAGER
# MANAGER CONTROLLER v1.3
#
# DESIGN:
# - Discover the configured outpost and its Supply Dock.
# - Coordinate order selection, transfer and completion.
# - Cancel empty orders when stock is insufficient and try another order.
# - Recover an existing dock order after restart.
# ==========================================

from . import orders, inventory, planner, transfer, completion


def discover_outpost_and_dock(get_component_fn, outpost_id):
    network = get_component_fn("outpost_network")

    if network is None:
        raise RuntimeError("Outpost Network unavailable")

    target_outpost = None

    for outpost_ref in network.outposts():
        if outpost_ref.id == outpost_id:
            target_outpost = outpost_ref
            break

    if target_outpost is None:
        raise RuntimeError(
            "Outpost not found: " + str(outpost_id)
        )

    dock_refs = []

    for building in target_outpost.buildings():
        if building.type_id == "supply_dock":
            dock_refs.append(building)

    if len(dock_refs) == 0:
        raise RuntimeError(
            "Supply Dock not found in outpost: " + str(outpost_id)
        )

    if len(dock_refs) > 1:
        raise RuntimeError(
            "Multiple Supply Docks found in outpost: " + str(outpost_id)
        )

    dock_ref = dock_refs[0]
    dock_id = dock_ref.id

    if not isinstance(dock_id, str) or not dock_id:
        raise RuntimeError("Invalid Supply Dock component ID")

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

    channels = {
        "ASSIGN_CHANNEL": channel_prefix + ".assign",
        "TRANSFER_CHANNEL": channel_prefix + ".transfer",
        "RESULT_CHANNEL": channel_prefix + ".result",
    }

    print("OUTPOST DETECTED:", outpost_id)
    print("SUPPLY DOCK DETECTED:", dock_id)
    print("ASSIGN CHANNEL:", channels["ASSIGN_CHANNEL"])
    print("TRANSFER CHANNEL:", channels["TRANSFER_CHANNEL"])
    print("RESULT CHANNEL:", channels["RESULT_CHANNEL"])

    return dock, channels


def get_current_dock_order_id(dock):
    return transfer.get_current_dock_order_id(dock)


def dock_is_ready(dock):
    return (
        dock.current_order() is None
        and not dock.is_enabled()
        and dock.total() == 0
    )


def build_current_transfer_plan(
    order_id,
    orders_api,
    dock,
    settings
):
    current_order = orders.find_order(
        orders_api,
        order_id
    )

    if current_order is None:
        raise RuntimeError(
            "Order not found during transfer planning: "
            + str(order_id)
        )

    current_inventory = inventory.get_inventory(
        settings["OUTPOST_IDS"]
    )

    plan = planner.build_transfer_plan(
        current_order,
        current_inventory,
        dock
    )

    if plan is None:
        print("TRANSFER PLAN UNAVAILABLE: INSUFFICIENT STOCK")
        return None

    print("REFRESHED TRANSFER PLAN:", plan)
    return plan


def cancel_order_if_empty(order_id, dock):
    if dock.total() > 0:
        print("ORDER CANNOT BE CANCELLED: DOCK HAS CARGO")
        return False

    return completion.cancel_empty_order(
        order_id,
        dock
    )


def process_order(
    order,
    plan,
    orders_api,
    comms,
    dock,
    settings,
    pending_results,
    sleep_fn
):
    order_id = orders.get_order_id(order)
    order_kind = orders.get_value(order, "kind")

    print("\n================================")
    print("PROCESSING ORDER:", order_id)
    print("KIND:", order_kind)
    print("================================")

    transfer.assign_order(
        order,
        dock,
        comms,
        settings["ASSIGN_CHANNEL"],
        settings["RESULT_CHANNEL"],
        pending_results,
        settings["RESULT_TIMEOUT_CYCLES"],
        settings["POLL_INTERVAL"],
        sleep_fn
    )

    plan = build_current_transfer_plan(
        order_id,
        orders_api,
        dock,
        settings
    )

    if plan is None:
        print("ORDER DEFERRED: INSUFFICIENT STOCK")

        if cancel_order_if_empty(order_id, dock):
            print("ORDER CANCELLED: TRYING NEXT ORDER")
            return "cancelled"

        return False

    accepted = transfer.execute_transfer_plan(
        order_id,
        plan,
        dock,
        orders_api,
        comms,
        settings["TRANSFER_CHANNEL"],
        settings["RESULT_CHANNEL"],
        pending_results,
        settings["RESULT_TIMEOUT_CYCLES"],
        settings["POLL_INTERVAL"],
        sleep_fn,
        settings["OUTPOST_IDS"]
    )

    if not accepted:
        print("TRANSFER PLAN DEFERRED: SOURCE STOCK CHANGED")

        if cancel_order_if_empty(order_id, dock):
            print("ORDER CANCELLED: TRYING NEXT ORDER")
            return "cancelled"

        print("ORDER RETAINED: DOCK ALREADY CONTAINS CARGO")
        return False

    return completion.wait_for_completion(
        order_id,
        order_kind,
        orders_api,
        dock,
        settings["COMPLETION_POLL_INTERVAL"],
        settings["DOCK_CLEAR_VERIFY_CYCLES"],
        sleep_fn
    )


def recover_existing_order(orders_api, dock, settings):
    current_id = get_current_dock_order_id(dock)

    if current_id is None:
        return None

    print("=== EXISTING DOCK ORDER FOUND ===")
    print("ORDER:", current_id)
    print("ENABLED:", dock.is_enabled())
    print("TOTAL:", dock.total())

    order = orders.find_order(
        orders_api,
        current_id
    )

    if order is None:
        raise RuntimeError(
            "Existing dock order not found in Orders API: "
            + str(current_id)
        )

    order_kind = orders.get_value(order, "kind")

    status = orders.get_order_status(
        orders_api,
        current_id,
        order_kind
    )

    print("EXISTING ORDER STATUS:", status)

    if status == "completed":
        if dock.is_enabled() or dock.total() != 0:
            raise RuntimeError(
                "Completed order still has active dock cargo"
            )

        completion.clear_completed_order(
            current_id,
            dock
        )

        return None

    if status in ("unknown", "expired"):
        raise RuntimeError(
            "Existing dock order cannot be recovered: "
            + str(status)
        )

    current_inventory = inventory.get_inventory(
        settings["OUTPOST_IDS"]
    )

    plan = planner.build_transfer_plan(
        order,
        current_inventory,
        dock
    )

    if plan is None:
        print("EXISTING ORDER HAS INSUFFICIENT STOCK")
        return order, None

    print("RECOVERED TRANSFER PLAN:", plan)
    return order, plan


def run(get_component_fn, sleep_fn, settings):
    outpost_id = settings.get("OUTPOST_ID")

    if not isinstance(outpost_id, str) or not outpost_id:
        raise RuntimeError("OUTPOST_ID is required")

    dock, channels = discover_outpost_and_dock(
        get_component_fn,
        outpost_id
    )

    orders_api = get_component_fn("orders")
    comms = get_component_fn("comms")

    if orders_api is None:
        raise RuntimeError("Orders component unavailable")

    if comms is None:
        raise RuntimeError("Signal Bus is unavailable")

    settings = dict(settings)
    settings["OUTPOST_IDS"] = [outpost_id]
    settings.update(channels)

    pending_results = []

    print("=== SUPPLY DOCK MANAGER v1.0 ===")
    print("MODE: CONTINUOUS")
    print("OUTPOST:", outpost_id)
    print("RESULT BUFFER: ENABLED")
    print("TRANSFER RESULT MATCHING: EXACT")
    print("TIMEOUT RECONCILIATION: ENABLED")
    print("INSUFFICIENT STOCK: CANCEL AND TRY NEXT ORDER")
    print("AUTOMATIC RETRY AFTER AMBIGUOUS TRANSFER: DISABLED")

    cycle = 0

    while True:
        cycle += 1

        print("\n================================")
        print("MANAGER CYCLE:", cycle)
        print("================================")

        try:
            recovered = recover_existing_order(
                orders_api,
                dock,
                settings
            )

            if recovered is not None:
                order, plan = recovered

                if plan is None:
                    if cancel_order_if_empty(
                        orders.get_order_id(order),
                        dock
                    ):
                        print("CANCELLED EMPTY ORDER: TRYING NEXT ORDER")
                        continue

                    print("ORDER WAITING: DOCK HAS CARGO")
                    sleep_fn(settings["POLL_INTERVAL"])
                    continue

                result = process_order(
                    order,
                    plan,
                    orders_api,
                    comms,
                    dock,
                    settings,
                    pending_results,
                    sleep_fn
                )

                if result is True:
                    print("RECOVERED ORDER CYCLE COMPLETE")
                elif result == "cancelled":
                    print("RECOVERED ORDER CANCELLED: TRYING NEXT ORDER")
                    continue
                else:
                    print("RECOVERED ORDER DEFERRED")
                    sleep_fn(settings["POLL_INTERVAL"])

                continue

            if not dock_is_ready(dock):
                print("DOCK BUSY")
                print(
                    "CURRENT ORDER:",
                    get_current_dock_order_id(dock)
                )
                print("ENABLED:", dock.is_enabled())
                print("TOTAL:", dock.total())

                sleep_fn(settings["POLL_INTERVAL"])
                continue

            current_inventory = inventory.get_inventory(
                settings["OUTPOST_IDS"]
            )

            print(
                "INVENTORY COUNT:",
                current_inventory.get("count")
            )

            order, plan = orders.select_order(
                orders_api,
                current_inventory,
                dock,
                settings["PRIORITY_WEEKLY"],
                settings["PRIORITY_CAMPAIGN"],
                planner.build_transfer_plan
            )

            if order is None:
                print("NO ELIGIBLE ORDERS")
                sleep_fn(settings["POLL_INTERVAL"])
                continue

            result = process_order(
                order,
                plan,
                orders_api,
                comms,
                dock,
                settings,
                pending_results,
                sleep_fn
            )

            if result is True:
                print("ORDER CYCLE COMPLETE")
            elif result == "cancelled":
                print("ORDER CANCELLED: TRYING NEXT ORDER")
                continue
            else:
                print("ORDER DEFERRED")
                sleep_fn(settings["POLL_INTERVAL"])

        except Exception as error:
            print("=== MANAGER ERROR ===")
            print(error)
            print("MANAGER HALTED")
            raise
