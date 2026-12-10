# ==========================================
# SUPPLY DOCK MANAGER
# TRANSFER EXECUTION v1.7
#
# Assigns orders and executes item transfers.
# ==========================================

from .inventory import get_inventory, get_source_count_by_id
from .orders import find_order, get_order_id
from .results import send_message, wait_for_result
from .reconciliation import (
    get_order_shipped_quantity,
    reconcile_zero_movement_result,
    reconcile_transfer_timeout
)


def get_current_dock_order_id(dock):
    order = dock.current_order()

    if order is None:
        return None

    return get_order_id(order)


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

    while result is None:
        result = reconcile_transfer_timeout(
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

        if result is not None:
            break

        print(
            "TRANSFER STILL IN PROGRESS:",
            order_id,
            item_id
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
