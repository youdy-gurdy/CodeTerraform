# ==========================================
# PRODUCTION
# TRANSFER UTILS v1.0
#
# DESIGN:
# - Validate transfer results.
# - Manage busy delivery retries.
# ==========================================


def transfer_succeeded(result, quantity):

    if not isinstance(result, dict):
        return False

    if not result.get("success"):
        return False

    if result.get("status") not in (
        "completed",
        "accepted"
    ):
        return False

    moved = result.get("moved")

    return (
        isinstance(moved, int)
        and not isinstance(moved, bool)
        and moved == quantity
    )


def transfer_result_value(result, key):

    if isinstance(result, dict):
        return result.get(key)

    return None


def delivery_retry_key(buffer_type, destination, item_id):

    return (
        buffer_type,
        destination,
        item_id
    )


def delivery_retry_waiting(retry_state, retry_key, cycle):

    state = retry_state.get(retry_key)

    if state is None:
        return False

    return cycle < state["next_attempt_cycle"]


def record_delivery_busy(
    retry_state,
    retry_key,
    cycle,
    retry_cycles
):

    previous_state = retry_state.get(retry_key)

    retry_state[retry_key] = {
        "next_attempt_cycle": cycle + retry_cycles
    }

    return previous_state is None


def clear_delivery_busy(retry_state, retry_key):

    previous_state = retry_state.pop(
        retry_key,
        None
    )

    return previous_state is not None