# ==========================================
# SUPPLY DOCK MANAGER
# TRANSFER RECONCILIATION v1.0
#
# DESIGN:
# - Reconcile shared order quantities across all docks.
# - Verify zero-movement transfer results.
# - Reconcile transfer state after acknowledgement timeouts.
# - Block automatic retries when execution is uncertain.
# ==========================================

from .inventory import get_inventory, get_source_count_by_id
from .orders import (
    find_order,
    get_order_status,
    get_value,
    validate_order_quantities
)
from .results import collect_results, find_pending_result


def get_order_shipped_quantity(order, item_id):
    if order is None:
        return None

    validate_order_quantities(order)

    shipped = get_value(order, "shipped", {}) or {}
    quantity = shipped.get(item_id, 0)

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity < 0
    ):
        return None

    return quantity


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

    validate_order_quantities(order)

    required = get_value(
        order,
        "requires"
    )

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

    validate_order_quantities(order)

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
