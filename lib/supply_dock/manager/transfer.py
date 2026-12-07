# ==========================================
# SUPPLY DOCK MANAGER
# TRANSFER EXECUTION v1.6
#
# DESIGN:
# - Assign orders and execute planned transfers.
# - Match asynchronous results to exact item variants.
# - Reconcile transfer state after acknowledgement timeouts.
# - Retry safely when source stock is consumed by concurrent production.
# - Defer the transfer plan when the order requirement is already filled.
# - Recheck shared order state after zero-movement transfer failures.
# - Reconcile no-active-order results before stopping the manager.
# ==========================================

from .inventory import get_inventory, get_source_count_by_id
from .orders import (
    find_order,
    get_order_id,
    get_order_status,
    get_value
)


def send_message(comms, channel, payload):
    result = comms.send(channel, payload)
    status = get_value(result, "status")
    print("MESSAGE SENT:", channel, status)

    if status != "ok":
        raise RuntimeError("Signal Bus message failed")

    return True


def collect_results(comms, result_channel, pending_results):
    collected = 0

    while True:
        received = comms.receive(result_channel)
        packet = get_value(received, "packet")

        if packet is None:
            break

        value = get_value(packet, "value")

        if not isinstance(value, dict):
            print("INVALID RESULT:", value)
            continue

        pending_results.append(value)
        collected += 1
        print("RESULT BUFFERED:", value)

    return collected


def find_pending_result(
    pending_results,
    action,
    order_id,
    transfer_match=None
):
    for index, result in enumerate(pending_results):
        if (
            result.get("action") != action
            or result.get("order_id") != order_id
        ):
            continue

        if transfer_match is not None:
            if result.get("source_id") != transfer_match["source_id"]:
                continue

            if result.get("item_id") != transfer_match["item_id"]:
                continue

            if result.get("requested") != transfer_match["requested"]:
                continue

            if result.get("properties") != transfer_match["properties"]:
                continue

        return pending_results.pop(index)

    return None


def wait_for_result(
    comms,
    result_channel,
    pending_results,
    action,
    order_id,
    result_timeout_cycles,
    poll_interval,
    sleep_fn,
    transfer_match=None
):
    print("=== WAITING FOR RESULT ===")
    print("ACTION:", action)
    print("ORDER:", order_id)

    if transfer_match is not None:
        print("EXPECTED TRANSFER:", transfer_match)

    for cycle in range(result_timeout_cycles):
        collect_results(
            comms,
            result_channel,
            pending_results
        )

        result = find_pending_result(
            pending_results,
            action,
            order_id,
            transfer_match
        )

        if result is not None:
            print("MATCHED RESULT:", result)
            return result

        sleep_fn(poll_interval)

    collect_results(
        comms,
        result_channel,
        pending_results
    )

    result = find_pending_result(
        pending_results,
        action,
        order_id,
        transfer_match
    )

    if result is not None:
        print("LATE RESULT RECEIVED:", result)
        return result

    print("RESULT TIMEOUT:", action, order_id)
    return None


def get_order_shipped_quantity(order, item_id):
    if order is None:
        return None

    shipped = get_value(order, "shipped", {}) or {}
    quantity = shipped.get(item_id, 0)

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
    ):
        return None

    return quantity


def get_current_dock_order_id(dock):
    order = dock.current_order()

    if order is None:
        return None

    return get_order_id(order)


def get_shared_order_remaining(
    orders_api,
    order_id,
    item_id,
    docks
):
    order = find_order(
        orders_api,
        order_id
    )

    if order is None:
        print("SHARED ORDER RECHECK FAILED: ORDER NOT FOUND")
        return None

    required = get_value(
        order,
        "requires",
        {}
    ) or {}

    shipped = get_value(
        order,
        "shipped",
        {}
    ) or {}

    required_quantity = required.get(item_id)
    shipped_quantity = shipped.get(item_id, 0)

    if (
        not isinstance(required_quantity, int)
        or isinstance(required_quantity, bool)
        or required_quantity < 0
    ):
        print("SHARED ORDER RECHECK FAILED: INVALID REQUIRED")
        return None

    if (
        not isinstance(shipped_quantity, int)
        or isinstance(shipped_quantity, bool)
        or shipped_quantity < 0
    ):
        print("SHARED ORDER RECHECK FAILED: INVALID SHIPPED")
        return None

    aggregate_cargo = 0

    for entry in docks:
        dock = entry.get("dock")

        if dock is None:
            print("SHARED ORDER RECHECK FAILED: DOCK MISSING")
            return None

        dock_quantity = dock.count(item_id)

        if (
            not isinstance(dock_quantity, int)
            or isinstance(dock_quantity, bool)
            or dock_quantity < 0
        ):
            print(
                "SHARED ORDER RECHECK FAILED: INVALID DOCK CARGO",
                entry.get("dock_id")
            )
            return None

        aggregate_cargo += dock_quantity

    remaining = max(
        0,
        required_quantity
        - shipped_quantity
        - aggregate_cargo
    )

    print("=== SHARED ORDER RECHECK ===")
    print("ORDER:", order_id)
    print("ITEM:", item_id)
    print("REQUIRED:", required_quantity)
    print("SHIPPED:", shipped_quantity)
    print("ALL DOCK CARGO:", aggregate_cargo)
    print("REMAINING:", remaining)

    return remaining


def reconcile_zero_movement_result(
    order_id,
    item_id,
    result_status,
    orders_api,
    docks
):
    print("=== ZERO-MOVEMENT TRANSFER RECONCILIATION ===")
    print("ORDER:", order_id)
    print("ITEM:", item_id)
    print("RESULT STATUS:", result_status)

    order = find_order(
        orders_api,
        order_id
    )

    if order is None:
        raise RuntimeError(
            "Transfer result could not be reconciled: "
            "shared order was not found."
        )

    order_kind = get_value(
        order,
        "kind"
    )

    if order_kind not in ("weekly", "campaign"):
        raise RuntimeError(
            "Transfer result could not be reconciled: "
            "invalid order kind."
        )

    status = get_order_status(
        orders_api,
        order_id,
        order_kind
    )

    print("SHARED ORDER STATUS:", status)

    if status == "completed":
        print(
            "TRANSFER DEFERRED: SHARED ORDER COMPLETED",
            order_id
        )
        return False

    if status != "active":
        raise RuntimeError(
            "Transfer result could not be reconciled: "
            "order status is " + str(status)
        )

    remaining = get_shared_order_remaining(
        orders_api,
        order_id,
        item_id,
        docks
    )

    if remaining is None:
        raise RuntimeError(
            "Transfer result could not be reconciled: "
            "shared order quantity is unavailable."
        )

    if remaining <= 0:
        print(
            "TRANSFER DEFERRED: SHARED ORDER REQUIREMENT FILLED",
            "ITEM:",
            item_id
        )
        return False

    raise RuntimeError(
        "Transfer returned no movement while the active "
        "order still requires items. "
        "REMAINING: " + str(remaining)
    )


def assign_order(
    order,
    dock,
    comms,
    assign_channel,
    result_channel,
    pending_results,
    result_timeout_cycles,
    poll_interval,
    sleep_fn
):
    order_id = get_order_id(order)

    print("=== ASSIGN ORDER ===")
    print("ORDER:", order_id)

    send_message(
        comms,
        assign_channel,
        {
            "action": "assign_order",
            "order_id": order_id
        }
    )

    result = wait_for_result(
        comms,
        result_channel,
        pending_results,
        "assign_order",
        order_id,
        result_timeout_cycles,
        poll_interval,
        sleep_fn
    )

    if result is None:
        current_id = get_current_dock_order_id(dock)
        enabled = dock.is_enabled()

        print("ASSIGNMENT TIMEOUT RECONCILIATION")
        print("DOCK ORDER:", current_id)
        print("DOCK ENABLED:", enabled)

        if current_id == order_id and enabled:
            print("ASSIGNMENT VERIFIED WITHOUT ACK:", order_id)
            return True

        raise RuntimeError(
            "Assignment acknowledgement timeout. "
            "Dock state does not confirm assignment."
        )

    if result.get("status") != "assigned":
        raise RuntimeError(
            "Order assignment rejected: "
            + str(result.get("message"))
        )

    if get_current_dock_order_id(dock) != order_id:
        raise RuntimeError("Dock order verification failed")

    if not dock.is_enabled():
        raise RuntimeError(
            "Dock is not enabled after assignment"
        )

    print("ASSIGNMENT VERIFIED:", order_id)
    return True


def reconcile_transfer_timeout(
    order_id,
    source_id,
    item_id,
    properties,
    requested,
    source_before,
    dock_before,
    shipped_before,
    dock,
    orders_api,
    comms,
    result_channel,
    pending_results,
    outpost_ids
):
    print("=== TRANSFER TIMEOUT RECONCILIATION ===")
    print("ORDER:", order_id)
    print("SOURCE:", source_id)
    print("ITEM:", item_id)
    print("PROPERTIES:", properties)
    print("REQUESTED:", requested)

    transfer_match = {
        "source_id": source_id,
        "item_id": item_id,
        "properties": properties,
        "requested": requested
    }

    collect_results(
        comms,
        result_channel,
        pending_results
    )

    late_result = find_pending_result(
        pending_results,
        "deliver",
        order_id,
        transfer_match
    )

    if late_result is not None:
        print("LATE TRANSFER RESULT:", late_result)

        if late_result.get("status") == "accepted":
            return late_result

        raise RuntimeError(
            "Late transfer result indicates failure or rejection. "
            "Inspect dock and inventory before continuing."
        )

    inventory_after = get_inventory(outpost_ids)

    source_after = get_source_count_by_id(
        inventory_after,
        source_id,
        item_id,
        properties
    )

    dock_after = dock.count(item_id)

    current_order = find_order(
        orders_api,
        order_id
    )

    shipped_after = get_order_shipped_quantity(
        current_order,
        item_id
    )

    source_delta = None
    dock_delta = None
    shipped_delta = None

    if source_before is not None and source_after is not None:
        source_delta = source_before - source_after

    if isinstance(dock_before, int) and isinstance(dock_after, int):
        dock_delta = dock_after - dock_before

    if (
        isinstance(shipped_before, int)
        and isinstance(shipped_after, int)
    ):
        shipped_delta = shipped_after - shipped_before

    print("SOURCE BEFORE:", source_before)
    print("SOURCE AFTER:", source_after)
    print("SOURCE DECREASE:", source_delta)
    print("DOCK BEFORE:", dock_before)
    print("DOCK AFTER:", dock_after)
    print("DOCK INCREASE:", dock_delta)
    print("SHIPPED BEFORE:", shipped_before)
    print("SHIPPED AFTER:", shipped_after)
    print("SHIPPED INCREASE:", shipped_delta)

    movement_observed = (
        (source_delta is not None and source_delta > 0)
        or (dock_delta is not None and dock_delta > 0)
        or (shipped_delta is not None and shipped_delta > 0)
    )

    print("MOVEMENT EVIDENCE:", movement_observed)

    if movement_observed:
        print(
            "TRANSFER MAY HAVE EXECUTED. "
            "AUTOMATIC RETRY BLOCKED."
        )
    else:
        print(
            "NO TRANSFER MOVEMENT CONFIRMED. "
            "AUTOMATIC RETRY BLOCKED."
        )

    raise RuntimeError(
        "Transfer acknowledgement timeout. "
        "State reconciliation completed. "
        "Automatic retry is disabled. "
        "Inspect order, dock and source inventory before restarting."
    )


def execute_transfer(
    order_id,
    transfer,
    dock,
    docks,
    orders_api,
    comms,
    transfer_channel,
    result_channel,
    pending_results,
    result_timeout_cycles,
    poll_interval,
    sleep_fn,
    outpost_ids
):
    source_id = transfer["source_id"]
    item_id = transfer["item_id"]
    properties = transfer.get("properties")
    quantity = transfer["quantity"]

    print("=== TRANSFER REQUEST ===")
    print("ORDER:", order_id)
    print("SOURCE:", source_id)
    print("ITEM:", item_id)
    print("PROPERTIES:", properties)
    print("QUANTITY:", quantity)

    inventory_before = get_inventory(outpost_ids)

    source_before = get_source_count_by_id(
        inventory_before,
        source_id,
        item_id,
        properties
    )

    if source_before is None:
        raise RuntimeError(
            "Transfer source missing from inventory scan: "
            + str(source_id)
        )

    if source_before < quantity:
        print("TRANSFER DEFERRED: SOURCE STOCK CHANGED")
        print("SOURCE COUNT:", source_before)
        print("REQUIRED:", quantity)
        return False

    dock_before = dock.count(item_id)

    current_order = find_order(
        orders_api,
        order_id
    )

    shipped_before = get_order_shipped_quantity(
        current_order,
        item_id
    )

    if shipped_before is None:
        raise RuntimeError(
            "Cannot read shipped quantity before transfer"
        )

    print("TRANSFER BASELINE:")
    print("SOURCE COUNT:", source_before)
    print("DOCK COUNT:", dock_before)
    print("SHIPPED COUNT:", shipped_before)

    transfer_match = {
        "source_id": source_id,
        "item_id": item_id,
        "properties": properties,
        "requested": quantity
    }

    send_message(
        comms,
        transfer_channel,
        {
            "action": "deliver",
            "order_id": order_id,
            "source_id": source_id,
            "item_id": item_id,
            "properties": properties,
            "quantity": quantity
        }
    )

    result = wait_for_result(
        comms,
        result_channel,
        pending_results,
        "deliver",
        order_id,
        result_timeout_cycles,
        poll_interval,
        sleep_fn,
        transfer_match
    )

    if result is None:
        return reconcile_transfer_timeout(
            order_id,
            source_id,
            item_id,
            properties,
            quantity,
            source_before,
            dock_before,
            shipped_before,
            dock,
            orders_api,
            comms,
            result_channel,
            pending_results,
            outpost_ids
        )

    print("TRANSFER RESULT:", result)

    result_status = result.get("status")

    if result_status == "insufficient_stock":
        print("TRANSFER DEFERRED: SOURCE VALIDATION FAILED")
        print("SOURCE COUNT:", result.get("source_count"))
        print("REQUIRED:", result.get("required", quantity))
        return False

    if result_status == "quantity_exceeded":
        print(
            "TRANSFER DEFERRED: ORDER REQUIREMENT ALREADY FILLED"
        )
        return False

    if (
        result_status == "partial_or_unverified"
        and result.get("moved") == 0
    ):
        return reconcile_zero_movement_result(
            order_id,
            item_id,
            result_status,
            orders_api,
            docks
        )

    if result_status == "no_active_order":
        return reconcile_zero_movement_result(
            order_id,
            item_id,
            result_status,
            orders_api,
            docks
        )

    if result_status != "accepted":
        raise RuntimeError(
            "Transfer rejected: "
            + str(result.get("message"))
        )

    return True


def execute_transfer_plan(
    order_id,
    plan,
    dock,
    docks,
    orders_api,
    comms,
    transfer_channel,
    result_channel,
    pending_results,
    result_timeout_cycles,
    poll_interval,
    sleep_fn,
    outpost_ids
):
    print("=== TRANSFER PLAN EXECUTION ===")
    print("TRANSFER COUNT:", len(plan))

    for transfer in plan:
        accepted = execute_transfer(
            order_id,
            transfer,
            dock,
            docks,
            orders_api,
            comms,
            transfer_channel,
            result_channel,
            pending_results,
            result_timeout_cycles,
            poll_interval,
            sleep_fn,
            outpost_ids
        )

        if not accepted:
            print("TRANSFER PLAN DEFERRED")
            return False

    print("ALL TRANSFERS ACCEPTED")
    return True
