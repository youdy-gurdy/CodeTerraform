# ==========================================
# SUPPLY DOCK MANAGER
# ORDER COMPLETION v1.1
#
# DESIGN:
# - Monitor order completion and dock state.
# - Cancel empty orders when required stock is unavailable.
# - Never clear an order while cargo remains in the dock.
# ==========================================

from .orders import get_order_status
from .transfer import get_current_dock_order_id


def cancel_empty_order(order_id, dock):
    current_id = get_current_dock_order_id(dock)

    if current_id is None:
        print("DOCK ORDER ALREADY CLEARED")
        return True

    if current_id != order_id:
        raise RuntimeError("Cannot cancel unexpected dock order")

    if dock.total() != 0:
        print("ORDER CANCELLATION BLOCKED: DOCK HAS CARGO")
        return False

    if dock.is_enabled():
        result = dock.set_enabled(False)

        if getattr(result, "status", None) != "ok":
            raise RuntimeError("Failed to disable Supply Dock")

    if dock.is_enabled():
        raise RuntimeError("Supply Dock is still enabled")

    print("=== CANCEL EMPTY ORDER ===")
    print("ORDER:", order_id)

    result = dock.clear_order()

    if getattr(result, "status", None) != "ok":
        raise RuntimeError("Supply Dock order cancellation failed")

    if dock.current_order() is not None:
        raise RuntimeError("Supply Dock order cancellation verification failed")

    print("ORDER CANCELLED:", order_id)
    return True


def clear_completed_order(order_id, dock):
    current_id = get_current_dock_order_id(dock)

    if current_id is None:
        print("DOCK ORDER ALREADY CLEARED")
        return True

    if current_id != order_id:
        raise RuntimeError("Cannot clear unexpected dock order")

    if dock.is_enabled() or dock.total() != 0:
        raise RuntimeError("Cannot clear active or loaded dock")

    print("=== CLEAR COMPLETED ORDER ===")
    print("ORDER:", order_id)

    result = dock.clear_order()

    if getattr(result, "status", None) != "ok":
        raise RuntimeError("Supply Dock order clear failed")

    if dock.current_order() is not None:
        raise RuntimeError("Dock order clear verification failed")

    print("DOCK ORDER CLEARED:", order_id)
    return True


def wait_for_completion(order_id, order_kind, orders_api, dock,
                         completion_poll_interval, dock_clear_verify_cycles,
                         sleep_fn):
    print("=== WAITING FOR COMPLETION ===")
    print("ORDER:", order_id)
    dock_clear_cycles = 0

    while True:
        current_id = get_current_dock_order_id(dock)

        if current_id not in (None, order_id):
            raise RuntimeError(
                "Unexpected dock order detected: " + str(current_id)
            )

        if not dock.is_enabled() and dock.total() == 0:
            dock_clear_cycles += 1
            print("DOCK CLEAR VERIFICATION:", dock_clear_cycles)

            status = get_order_status(orders_api, order_id, order_kind)
            print("ORDER STATUS:", status)

            if status == "completed":
                clear_completed_order(order_id, dock)
                print("ORDER COMPLETED:", order_id)
                return True

            if status == "expired":
                raise RuntimeError(
                    "Weekly order expired before completion"
                )

            if status == "unknown":
                raise RuntimeError(
                    "Order disappeared without completion record"
                )

            if dock_clear_cycles >= dock_clear_verify_cycles:
                raise RuntimeError(
                    "Dock cleared but order completion could not be verified"
                )
        else:
            dock_clear_cycles = 0

        sleep_fn(completion_poll_interval)
