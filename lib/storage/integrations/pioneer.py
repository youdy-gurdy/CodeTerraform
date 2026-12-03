# ==========================================
# STORAGE MANAGER
# PIONEER INTEGRATION v1.1
#
# DESIGN:
# - Deliver Pioneer cargo to allocated outpost storage.
# - Preserve exact item properties for each cargo variant.
# - Revalidate cargo and destination before each transfer.
# - Verify transfer results through the Transfer Executor.
# - Stop processing on unverified transfers without automatic retry.
# ==========================================

from storage.core.destinations import get_destinations

from storage.logistics.transfer import (
    execute_pioneer_delivery,
)


DEFAULT_PIONEER_ID = "pioneer_1"


def make_result(success, status, message, **kwargs):

    result = {
        "success": success,
        "status": status,
        "message": message,
    }

    result.update(kwargs)

    return result


def get_pioneer_cargo(pioneer):

    variants = []

    for stack in pioneer.cargo.stacks():

        if stack.count <= 0:
            continue

        item_id = stack.id
        properties = stack.properties

        existing = None

        for variant in variants:

            if (
                variant["item_id"] == item_id
                and variant["properties"] == properties
            ):
                existing = variant
                break

        if existing is None:

            variants.append({
                "item_id": item_id,
                "properties": properties,
                "quantity": stack.count,
            })

        else:

            existing["quantity"] += stack.count

    return variants, "ok"


def revalidate_cargo(
    pioneer,
    item_id,
    expected_quantity,
    properties=None
):

    try:

        current_cargo, status = get_pioneer_cargo(
            pioneer
        )

    except Exception as error:

        return make_result(
            False,
            "cargo_revalidation_error",
            str(error)
        )

    if status != "ok":

        return make_result(
            False,
            status,
            "Cargo could not be read."
        )

    current_quantity = 0

    for variant in current_cargo:

        if (
            variant["item_id"] == item_id
            and variant["properties"] == properties
        ):
            current_quantity += variant["quantity"]

    if current_quantity != expected_quantity:

        return make_result(
            False,
            "cargo_quantity_changed",
            "Cargo variant quantity changed before transfer.",
            item_id=item_id,
            properties=properties,
            expected_quantity=expected_quantity,
            current_quantity=current_quantity
        )

    return make_result(
        True,
        "ok",
        "Cargo variant quantity verified",
        item_id=item_id,
        properties=properties,
        current_quantity=current_quantity
    )


def find_destination(
    outpost_id,
    item_id,
    quantity,
    properties=None
):

    try:

        result = get_destinations(
            outpost_id,
            [{
                "item_id": item_id,
                "quantity": quantity,
                "properties": properties,
            }]
        )

    except Exception as error:

        return make_result(
            False,
            "destination_error",
            str(error)
        )

    if not isinstance(result, dict):

        return make_result(
            False,
            "invalid_destination_result",
            "Destination Manager returned an invalid result."
        )

    if result.get("scan_errors"):

        return make_result(
            False,
            "inventory_scan_error",
            "Inventory scan failed.",
            scan_errors=result.get("scan_errors")
        )

    allocations = result.get("items", [])

    if not isinstance(allocations, list) or len(allocations) != 1:

        return make_result(
            False,
            "invalid_destination_allocation",
            "Expected exactly one destination allocation.",
            destination_result=result
        )

    allocation = allocations[0]

    allocated = allocation.get("allocated", 0)
    unallocated = allocation.get("unallocated", quantity)

    if allocated != quantity or unallocated != 0:

        return make_result(
            False,
            "destination_capacity_insufficient",
            allocation.get(
                "reason",
                "Destination capacity is insufficient."
            ),
            allocated=allocated,
            unallocated=unallocated,
            reason=allocation.get("reason")
        )

    destinations = allocation.get(
        "destinations",
        []
    )

    if not isinstance(destinations, list) or len(destinations) != 1:

        return make_result(
            False,
            "invalid_destination_record",
            "Expected exactly one destination.",
            destinations=destinations
        )

    destination = destinations[0]

    equipment_id = destination.get(
        "equipment_id"
    )

    if not equipment_id:

        return make_result(
            False,
            "destination_missing",
            "Destination equipment ID is missing."
        )

    return make_result(
        True,
        "ready",
        "Destination capacity verified.",
        equipment_id=equipment_id,
        equipment_name=destination.get("equipment_name"),
        equipment_type=destination.get("equipment_type"),
        allocated=allocated,
        unallocated=unallocated
    )


def deliver_cargo(
    outpost_id,
    pioneer_id=DEFAULT_PIONEER_ID
):

    try:

        pioneer = get_component(pioneer_id)

    except Exception as error:

        return make_result(
            False,
            "pioneer_lookup_error",
            str(error),
            pioneer_id=pioneer_id
        )

    if pioneer is None:

        return make_result(
            False,
            "pioneer_missing",
            "Pioneer not found.",
            pioneer_id=pioneer_id
        )

    try:

        pioneer_status = pioneer.status()

    except Exception as error:

        return make_result(
            False,
            "pioneer_status_error",
            str(error),
            pioneer_id=pioneer_id
        )

    if pioneer_status != "idle":

        return make_result(
            False,
            "pioneer_not_idle",
            "Pioneer is not idle.",
            pioneer_id=pioneer_id,
            pioneer_status=pioneer_status
        )

    try:

        cargo, cargo_status = get_pioneer_cargo(
            pioneer
        )

    except Exception as error:

        return make_result(
            False,
            "cargo_read_error",
            str(error),
            pioneer_id=pioneer_id
        )

    if cargo_status != "ok":

        return make_result(
            False,
            cargo_status,
            "Cargo could not be read.",
            pioneer_id=pioneer_id
        )

    if not cargo:

        return make_result(
            True,
            "empty",
            "Pioneer cargo is empty.",
            pioneer_id=pioneer_id,
            items=[]
        )

    results = []

    for variant in cargo:

        item_id = variant["item_id"]
        properties = variant["properties"]
        quantity = variant["quantity"]

        validation = revalidate_cargo(
            pioneer,
            item_id,
            quantity,
            properties
        )

        if not validation.get("success"):

            return make_result(
                False,
                validation.get("status"),
                validation.get("message"),
                pioneer_id=pioneer_id,
                items=results,
                failed_item=item_id,
                failed_properties=properties
            )

        destination = find_destination(
            outpost_id,
            item_id,
            quantity,
            properties
        )

        if not destination.get("success"):

            return make_result(
                False,
                destination.get("status"),
                destination.get("message"),
                pioneer_id=pioneer_id,
                items=results,
                failed_item=item_id,
                failed_properties=properties,
                destination_result=destination
            )

        validation = revalidate_cargo(
            pioneer,
            item_id,
            quantity,
            properties
        )

        if not validation.get("success"):

            return make_result(
                False,
                validation.get("status"),
                validation.get("message"),
                pioneer_id=pioneer_id,
                items=results,
                failed_item=item_id,
                failed_properties=properties
            )

        destination = find_destination(
            outpost_id,
            item_id,
            quantity,
            properties
        )

        if not destination.get("success"):

            return make_result(
                False,
                destination.get("status"),
                destination.get("message"),
                pioneer_id=pioneer_id,
                items=results,
                failed_item=item_id,
                failed_properties=properties,
                destination_result=destination
            )

        equipment_id = destination.get(
            "equipment_id"
        )

        try:

            transfer = execute_pioneer_delivery(
                outpost_id,
                item_id,
                quantity,
                pioneer_id=pioneer_id,
                properties=properties
            )

        except Exception as error:

            return make_result(
                False,
                "transfer_error",
                str(error),
                pioneer_id=pioneer_id,
                items=results,
                failed_item=item_id,
                failed_properties=properties,
                outpost_id=outpost_id,
                equipment_id=equipment_id,
                retry_required=False
            )

        results.append({
            "item_id": item_id,
            "properties": properties,
            "quantity": quantity,
            "outpost_id": outpost_id,
            "equipment_id": equipment_id,
            "transfer": transfer,
        })

        if not transfer.get("success"):

            return make_result(
                False,
                "transfer_stopped",
                "Transfer failed or could not be verified. Remaining cargo was not processed.",
                pioneer_id=pioneer_id,
                items=results,
                failed_item=item_id,
                failed_properties=properties,
                outpost_id=outpost_id,
                equipment_id=equipment_id,
                retry_required=False
            )

    return make_result(
        True,
        "completed",
        "All Pioneer cargo variants were delivered and verified.",
        pioneer_id=pioneer_id,
        items=results
    )
