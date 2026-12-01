# ==========================================
# STORAGE MANAGER
# TRANSFER EXECUTOR v1.1
#
# DESIGN:
# - Execute transfers through source and destination adapters.
# - Preserve exact item properties throughout transfers.
# - Verify completed movement using the transfer API result.
# - Revalidate transfer conditions immediately before execution.
# - Support concurrent transfers without reservations.
# - Treat Supply Dock transfers as accepted pending shipment verification.
# ==========================================

from .adapters import (
    get_source_adapter,
    get_destination_adapter,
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


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_transfer_components(source_id, destination_id):

    source = get_component(source_id)

    if source is None:
        return None, None, "source_missing"

    destination = get_component(destination_id)

    if destination is None:
        return None, None, "destination_missing"

    return source, destination, "ok"


def resolve_transfer_context(source_id, destination_id):

    source, destination, status = get_transfer_components(
        source_id,
        destination_id
    )

    if status != "ok":

        return None, make_result(
            False,
            status,
            "Transfer component is unavailable",
            source_id=source_id,
            destination_id=destination_id
        )

    try:

        source_adapter = get_source_adapter(source)

        destination_adapter = get_destination_adapter(
            destination
        )

    except Exception as error:

        return None, make_result(
            False,
            "adapter_error",
            str(error),
            source_id=source_id,
            destination_id=destination_id
        )

    if source_adapter is None:

        return None, make_result(
            False,
            "unsupported_source",
            "Source equipment is not supported",
            source_id=source_id
        )

    if destination_adapter is None:

        return None, make_result(
            False,
            "unsupported_destination",
            "Destination equipment is not supported",
            destination_id=destination_id
        )

    context = {
        "source_id": source_id,
        "destination_id": destination_id,
        "source": source,
        "destination": destination,
        "source_adapter": source_adapter,
        "destination_adapter": destination_adapter,
        "source_type": source_adapter.name,
        "destination_type": destination_adapter.name,
    }

    return context, None


def validate_request(
    source_id,
    destination_id,
    item_id,
    quantity
):

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity <= 0
    ):

        return make_result(
            False,
            "invalid_quantity",
            "Quantity must be a positive integer"
        )

    if not all(
        isinstance(value, str) and value
        for value in (
            source_id,
            destination_id,
            item_id,
        )
    ):

        return make_result(
            False,
            "invalid_request",
            "Source, destination and item IDs are required"
        )

    if source_id == destination_id:

        return make_result(
            False,
            "same_endpoint",
            "Source and destination must be different"
        )

    return None


def validate_adapter(
    adapter,
    component,
    item_id,
    quantity,
    properties,
    role
):

    try:

        valid, status, details = adapter.validate(
            component,
            item_id,
            quantity,
            properties
        )

        if not isinstance(details, dict):
            details = {}

        if not valid:

            return make_result(
                False,
                status or "{}_validation_failed".format(role),
                "{} validation failed".format(role.capitalize()),
                item_id=item_id,
                properties=properties,
                **details
            ), None

        return None, details

    except Exception as error:

        return make_result(
            False,
            "{}_read_error".format(role),
            str(error),
            item_id=item_id,
            properties=properties
        ), None


def preflight_transfer(
    source_id,
    destination_id,
    item_id,
    quantity,
    properties=None
):

    request_error = validate_request(
        source_id,
        destination_id,
        item_id,
        quantity
    )

    if request_error:
        return request_error

    try:

        context, context_error = resolve_transfer_context(
            source_id,
            destination_id
        )

        if context_error:
            return context_error

    except Exception as error:

        return make_result(
            False,
            "component_error",
            str(error),
            source_id=source_id,
            destination_id=destination_id
        )

    source_error, source_details = validate_adapter(
        context["source_adapter"],
        context["source"],
        item_id,
        quantity,
        properties,
        "source"
    )

    if source_error:
        return source_error

    destination_error, destination_details = validate_adapter(
        context["destination_adapter"],
        context["destination"],
        item_id,
        quantity,
        properties,
        "destination"
    )

    if destination_error:
        return destination_error

    return make_result(
        True,
        "ready",
        "Transfer preflight completed",
        source_id=source_id,
        destination_id=destination_id,
        source_type=context["source_type"],
        destination_type=context["destination_type"],
        item_id=item_id,
        properties=properties,
        quantity=quantity,
        source_count=source_details.get("source_count"),
        destination_count=destination_details.get(
            "destination_count"
        ),
        destination_space=destination_details.get(
            "destination_space"
        )
    )


def verify_transfer_result(
    transfer_error,
    transfer_status,
    moved,
    quantity
):

    if transfer_error is not None:
        return False

    if transfer_status != "ok":
        return False

    if (
        not isinstance(moved, int)
        or isinstance(moved, bool)
    ):
        return False

    if moved != quantity:
        return False

    return True


def execute_transfer(
    source_id,
    destination_id,
    item_id,
    quantity,
    properties=None
):

    request_error = validate_request(
        source_id,
        destination_id,
        item_id,
        quantity
    )

    if request_error:
        return request_error

    preflight = preflight_transfer(
        source_id,
        destination_id,
        item_id,
        quantity,
        properties
    )

    if not preflight.get("success"):
        return preflight

    try:

        context, context_error = resolve_transfer_context(
            source_id,
            destination_id
        )

        if context_error:
            return context_error

    except Exception as error:

        return make_result(
            False,
            "component_error",
            str(error),
            source_id=source_id,
            destination_id=destination_id
        )

    source = context["source"]
    destination = context["destination"]

    source_adapter = context["source_adapter"]
    destination_adapter = context["destination_adapter"]

    source_error, source_details = validate_adapter(
        source_adapter,
        source,
        item_id,
        quantity,
        properties,
        "source"
    )

    if source_error:
        return source_error

    destination_error, destination_details = validate_adapter(
        destination_adapter,
        destination,
        item_id,
        quantity,
        properties,
        "destination"
    )

    if destination_error:
        return destination_error

    transfer = None
    connection = None
    transfer_error = None

    try:

        transfer, connection = source_adapter.transfer(
            source,
            destination,
            destination_id,
            item_id,
            quantity,
            properties
        )

    except Exception as error:

        transfer_error = str(error)

    if transfer_error is not None:

        transfer_status = "exception"
        transfer_message = transfer_error
        moved = None

    elif connection is not None:

        connection_status = get_value(
            connection,
            "status"
        )

        if connection_status != "ok":

            transfer_status = (
                connection_status or "connection_failed"
            )

            transfer_message = get_value(
                connection,
                "message",
                "Connection failed"
            )

            moved = None

        elif transfer is None:

            transfer_status = "transfer_unavailable"
            transfer_message = "Transfer result is unavailable"
            moved = None

        else:

            transfer_status = get_value(
                transfer,
                "status",
                "unknown"
            )

            transfer_message = get_value(
                transfer,
                "message",
                ""
            )

            moved = get_value(
                transfer,
                "moved"
            )

    elif transfer is None:

        transfer_status = "transfer_unavailable"
        transfer_message = "Transfer result is unavailable"
        moved = None

    else:

        transfer_status = get_value(
            transfer,
            "status",
            "unknown"
        )

        transfer_message = get_value(
            transfer,
            "message",
            ""
        )

        moved = get_value(
            transfer,
            "moved"
        )

    transfer_verified = verify_transfer_result(
        transfer_error,
        transfer_status,
        moved,
        quantity
    )

    if not transfer_verified:

        return make_result(
            False,
            "partial_or_unverified",
            "Full transfer was not confirmed by transfer API",
            source_id=source_id,
            destination_id=destination_id,
            source_type=context["source_type"],
            destination_type=context["destination_type"],
            item_id=item_id,
            properties=properties,
            requested=quantity,
            moved=moved,
            transfer_status=transfer_status,
            transfer_message=transfer_message,
            transfer_error=transfer_error,
            transfer_verified=False,
            source_delta=None,
            destination_delta=None,
            source_verified=None,
            destination_verified=None,
            inventory_delta_verification=False
        )

    is_supply_dock = (
        destination_adapter.name == "supply_dock"
    )

    if is_supply_dock:

        completion_message = (
            "Transfer API reported full movement; "
            "shipment verification is pending"
        )

        completion_status = "accepted"

    else:

        completion_message = (
            "Transfer API confirmed full movement"
        )

        completion_status = "completed"

    return make_result(
        True,
        completion_status,
        completion_message,
        source_id=source_id,
        destination_id=destination_id,
        source_type=context["source_type"],
        destination_type=context["destination_type"],
        item_id=item_id,
        properties=properties,
        requested=quantity,
        moved=moved,
        transfer_status=transfer_status,
        transfer_message=transfer_message,
        transfer_error=transfer_error,
        transfer_verified=True,
        source_delta=None,
        destination_delta=None,
        source_verified=None,
        destination_verified=None,
        inventory_delta_verification=False,
        shipment_verification_pending=is_supply_dock,
        review_required=False
    )


def preflight_pioneer_delivery(
    equipment_id,
    item_id,
    quantity,
    pioneer_id=DEFAULT_PIONEER_ID,
    properties=None
):

    result = preflight_transfer(
        pioneer_id,
        equipment_id,
        item_id,
        quantity,
        properties
    )

    result.update({
        "pioneer_id": pioneer_id,
        "equipment_id": equipment_id,
        "item_id": item_id,
        "properties": properties,
        "quantity": quantity,
    })

    return result


def execute_pioneer_delivery(
    equipment_id,
    item_id,
    quantity,
    pioneer_id=DEFAULT_PIONEER_ID,
    properties=None
):

    result = execute_transfer(
        pioneer_id,
        equipment_id,
        item_id,
        quantity,
        properties
    )

    result.update({
        "pioneer_id": pioneer_id,
        "equipment_id": equipment_id,
        "item_id": item_id,
        "properties": properties,
        "quantity": quantity,
    })

    return result
