# ==========================================
# SUPPLY DOCK MANAGER
# ASYNC RESULTS v1.0
#
# DESIGN:
# - Send Signal Bus messages.
# - Collect asynchronous results.
# - Buffer unmatched results.
# - Match results to exact transfer requests.
# - Wait for results with bounded polling.
# ==========================================

from .orders import get_value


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
