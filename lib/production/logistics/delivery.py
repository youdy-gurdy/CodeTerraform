# ==========================================
# PRODUCTION
# DELIVERY v1.2
#
# DESIGN:
# - Deliver shared output buffers to allocated destinations.
# - Use the actual output buffer as the transfer source.
# - Retry busy transfers using cycle-based tracking.
# ==========================================

from storage.core.destinations import get_destination
from storage.logistics.transfer import execute_transfer

from production.utils.slot import (
    slot_item_count,
    slot_item_summary,
)

from production.utils.transfer import (
    transfer_succeeded,
    transfer_result_value,
    delivery_retry_key,
    delivery_retry_waiting,
    record_delivery_busy,
    clear_delivery_busy,
)


def deliver_buffer(
    machine_id,
    outpost_id,
    buffer_type,
    slot,
    retry_state,
    cycle,
    retry_cycles
):

    delivered_by_item = {}

    output_items = slot_item_summary(slot)

    if not output_items:
        return delivered_by_item

    for item_id in list(output_items.keys()):

        available = slot_item_count(slot, item_id)

        if available <= 0:
            continue

        plan = get_destination(
            outpost_id,
            item_id,
            available
        )

        if not plan:
            print(
                buffer_type.upper(),
                "DESTINATION LOOKUP FAILED:",
                item_id
            )
            continue

        destinations = plan.get("destinations", [])

        if not destinations:
            print(
                buffer_type.upper(),
                "WAITING FOR CAPACITY:",
                item_id,
                available
            )
            continue

        for destination in destinations:

            equipment_id = destination.get("equipment_id")
            amount = destination.get("quantity", 0)

            if not equipment_id or amount <= 0:
                continue

            current_count = slot_item_count(slot, item_id)

            amount = min(amount, current_count)

            if amount <= 0:
                break

            retry_key = delivery_retry_key(
                buffer_type,
                equipment_id,
                item_id
            )

            if delivery_retry_waiting(
                retry_state,
                retry_key,
                cycle
            ):
                continue

            is_retry = retry_key in retry_state

            if not is_retry:
                print(
                    buffer_type.upper(),
                    "TRANSFER REQUEST:",
                    "SOURCE:", machine_id,
                    "DESTINATION:", equipment_id,
                    "ITEM:", item_id,
                    "QUANTITY:", amount
                )

            result = execute_transfer(
                machine_id,
                equipment_id,
                item_id,
                amount,
                local_output_slot=slot
            )

            result_status = transfer_result_value(
                result,
                "status"
            )

            if result_status == "busy":

                first_busy = record_delivery_busy(
                    retry_state,
                    retry_key,
                    cycle,
                    retry_cycles
                )

                if first_busy:
                    print(
                        "DELIVERY BUSY:",
                        "RETRY IN",
                        retry_cycles,
                        "CYCLES"
                    )

                continue

            was_busy = clear_delivery_busy(
                retry_state,
                retry_key
            )

            if was_busy:
                print("DELIVERY BUSY CLEARED")

            if transfer_succeeded(result, amount):

                moved = result["moved"]

                delivered_by_item[item_id] = (
                    delivered_by_item.get(item_id, 0)
                    + moved
                )

                print(
                    buffer_type.upper(),
                    "TRANSFER VERIFIED:",
                    item_id,
                    moved
                )

            else:

                print(
                    buffer_type.upper(),
                    "TRANSFER FAILED:",
                    item_id,
                    "REQUESTED:", amount,
                    "STATUS:", result_status,
                    "MESSAGE:", transfer_result_value(
                        result,
                        "message"
                    ),
                    "MOVED:", transfer_result_value(
                        result,
                        "moved"
                    )
                )

            if slot_item_count(slot, item_id) <= 0:
                break

    return delivered_by_item
