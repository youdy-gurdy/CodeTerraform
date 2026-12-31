# ==========================================
# STORAGE MANAGER
# TRANSFER EXECUTOR v1.10
#
# DESIGN:
# - Execute transfers through source and destination adapters.
# - Preserve exact item properties throughout transfers.
# - Route explicit waste transfers through the disposal InputSlot.
# - Verify completed movement using the transfer API result.
# - Revalidate transfer conditions immediately before execution.
# - Detect duplicate material variant slots after delivery.
# ==========================================

from .adapters.registry import (
    get_source_adapter,
    get_destination_adapter,
)

from .adapters.common import (
    get_item_count,
    is_battery_item,
    transfer_input,
)

from storage.core.destinations import get_destination
from storage.core.query import get_outposts_snapshot


DEFAULT_PIONEER_ID = "pioneer_1"

BATTERY_CHARGER_ALLOWED_PEERS = (
    "warehouse",
)

STORAGE_BIN_ALLOWED_SOURCES = (
    "warehouse",
    "storage_bin",
    "inventory",
    "drone_station",
)

RADIOACTIVE_ITEM_IDS = (
    "raw_uranium",
    "fuel_rod",
)

RADIOACTIVE_TRANSFER_ROUTES = {
    "raw_uranium": (
        ("lead_cask", "fuel_assembler"),
        ("lead_cask", "supply_dock"),
        ("lead_cask", "drone_cargo"),
        ("drone_cargo", "lead_cask"),
    ),
    "fuel_rod": (
        ("fuel_assembler", "lead_cask"),
        ("lead_cask", "supply_dock"),
        ("lead_cask", "reactor"),
        ("lead_cask", "drone_cargo"),
        ("drone_cargo", "lead_cask"),
    ),
}


def validate_radioactive_transfer_route(
    source_type,
    destination_type,
    item_id
):

    if item_id not in RADIOACTIVE_ITEM_IDS:
        return True

    allowed_routes = RADIOACTIVE_TRANSFER_ROUTES.get(
        item_id,
        ()
    )

    return (
        source_type,
        destination_type
    ) in allowed_routes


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


def validate_transfer_route(source_type, destination_type):

    source_is_charger = source_type == "battery_charger"
    destination_is_charger = destination_type == "battery_charger"

    if not source_is_charger and not destination_is_charger:
        return True

    if source_is_charger and destination_is_charger:
        return False

    if source_is_charger:
        return destination_type in BATTERY_CHARGER_ALLOWED_PEERS

    return source_type in ("warehouse", "inventory")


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

    if (
        destination_adapter.name == "storage_bin"
        and source_adapter.name not in STORAGE_BIN_ALLOWED_SOURCES
    ):

        return None, make_result(
            False,
            "unsupported_transfer_route",
            "Storage Bin destinations require Warehouse, Storage Bin, Inventory or Drone Station sources",
            source_id=source_id,
            destination_id=destination_id,
            source_type=source_adapter.name,
            destination_type=destination_adapter.name
        )

    if not validate_transfer_route(
        source_adapter.name,
        destination_adapter.name
    ):

        return None, make_result(
            False,
            "unsupported_transfer_route",
            "Battery Charger transfers require Warehouse or Inventory as source and Warehouse as destination",
            source_id=source_id,
            destination_id=destination_id,
            source_type=source_adapter.name,
            destination_type=destination_adapter.name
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

            error_details = dict(details)

            error_details.setdefault("item_id", item_id)
            error_details.setdefault("properties", properties)

            return make_result(
                False,
                status or "{}_validation_failed".format(role),
                "{} validation failed".format(role.capitalize()),
                **error_details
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


def validate_source_adapter(
    adapter,
    component,
    item_id,
    quantity,
    properties,
    local_output_slot=None
):

    if adapter.name == "fabricator" and local_output_slot is not None:

        try:

            source_count = get_item_count(
                local_output_slot,
                item_id,
                properties
            )

            if source_count < quantity:

                return make_result(
                    False,
                    "insufficient_stock",
                    "Fabricator output buffer validation failed",
                    source_count=source_count,
                    required=quantity,
                    properties=properties,
                    item_id=item_id
                ), None

            return None, {
                "source_count": source_count,
                "properties": properties,
            }

        except Exception as error:

            return make_result(
                False,
                "source_read_error",
                str(error),
                item_id=item_id,
                properties=properties
            ), None

    if (
        adapter.name != "battery_charger"
        or local_output_slot is None
    ):

        return validate_adapter(
            adapter,
            component,
            item_id,
            quantity,
            properties,
            "source"
        )

    if not is_battery_item(item_id):

        return make_result(
            False,
            "unsupported_battery_item",
            "Battery Charger supports battery items only",
            item_id=item_id,
            properties=properties
        ), None

    try:

        source_count = get_item_count(
            local_output_slot,
            item_id,
            properties
        )

        if source_count < quantity:

            return make_result(
                False,
                "insufficient_stock",
                "Source validation failed",
                source_count=source_count,
                required=quantity,
                properties=properties,
                item_id=item_id
            ), None

        return None, {
            "source_count": source_count,
            "properties": properties,
        }

    except Exception as error:

        return make_result(
            False,
            "source_read_error",
            str(error),
            item_id=item_id,
            properties=properties
        ), None


def preflight_transfer(
    source_id,
    destination_id,
    item_id,
    quantity,
    properties=None,
    local_output_slot=None,
    local_input_slot=None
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

    source_type = context["source_type"]
    destination_type = context["destination_type"]

    if not validate_radioactive_transfer_route(
        source_type,
        destination_type,
        item_id
    ):

        return make_result(
            False,
            "radioactive_transfer_route_denied",
            "Radioactive items can only use approved shielded logistics routes",
            source_id=source_id,
            destination_id=destination_id,
            source_type=source_type,
            destination_type=destination_type,
            item_id=item_id
        )

    if (
        destination_type in (
            "fuel_assembler",
            "reactor",
            "lightning_rod"
        )
        and local_input_slot is None
    ):

        return make_result(
            False,
            "local_input_required",
            "Machine transfer requires its local InputSlot",
            source_id=source_id,
            destination_id=destination_id,
            destination_type=destination_type
        )

    if (
        source_type == "battery_charger"
        and local_output_slot is None
    ):

        return make_result(
            False,
            "local_output_required",
            "Battery Charger source validation requires the local Charger output slot",
            source_id=source_id,
            destination_id=destination_id
        )

    source_error, source_details = validate_source_adapter(
        context["source_adapter"],
        context["source"],
        item_id,
        quantity,
        properties,
        local_output_slot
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
        source_type=source_type,
        destination_type=destination_type,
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
    properties=None,
    local_input_slot=None,
    local_output_slot=None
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
        properties,
        local_output_slot,
        local_input_slot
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

    source_type = context["source_type"]
    destination_type = context["destination_type"]

    if not validate_radioactive_transfer_route(
        source_type,
        destination_type,
        item_id
    ):

        return make_result(
            False,
            "radioactive_transfer_route_denied",
            "Radioactive items can only use approved shielded logistics routes",
            source_id=source_id,
            destination_id=destination_id,
            source_type=source_type,
            destination_type=destination_type,
            item_id=item_id
        )

    if (
        source_type in ("warehouse", "inventory")
        and destination_type == "battery_charger"
        and local_input_slot is None
    ):

        return make_result(
            False,
            "local_input_required",
            "Warehouse or Inventory to Battery Charger transfer requires the local Charger input slot",
            source_id=source_id,
            destination_id=destination_id
        )

    if (
        source_type == "battery_charger"
        and destination_type == "warehouse"
        and local_output_slot is None
    ):

        return make_result(
            False,
            "local_output_required",
            "Battery Charger to Warehouse transfer requires the local Charger output slot",
            source_id=source_id,
            destination_id=destination_id
        )

    if (
        destination_type in (
            "fuel_assembler",
            "reactor",
            "waste_disposal",
            "terraformer",
            "dispenser",
            "lightning_rod"
        )
        and local_input_slot is None
    ):

        return make_result(
            False,
            "local_input_required",
            "Machine transfer requires its local InputSlot",
            source_id=source_id,
            destination_id=destination_id,
            destination_type=destination_type
        )

    source_error, source_details = validate_source_adapter(
        source_adapter,
        source,
        item_id,
        quantity,
        properties,
        local_output_slot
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

        if (
            source_type in ("warehouse", "inventory")
            and destination_type == "battery_charger"
        ):

            transfer, connection = transfer_input(
                local_input_slot,
                source_id,
                item_id,
                quantity,
                properties
            )

        elif (
            source_type == "battery_charger"
            and destination_type == "warehouse"
        ):

            connection = local_output_slot.connect(
                destination_id
            )

            if connection.status == "ok":

                connected_id = local_output_slot.connected_id()

                if connected_id == destination_id:

                    transfer = local_output_slot.send(
                        item_id,
                        quantity,
                        properties,
                        "exact"
                    )

        elif (
            source_type == "fabricator"
            and local_output_slot is not None
        ):

            connection = local_output_slot.connect(
                destination_id
            )

            if connection.status == "ok":

                connected_id = local_output_slot.connected_id()

                if connected_id == destination_id:

                    transfer = local_output_slot.send(
                        item_id,
                        quantity,
                        properties,
                        "exact"
                    )

        elif destination_type in (
            "fuel_assembler",
            "reactor"
        ):

            transfer, connection = transfer_input(
                local_input_slot,
                source_id,
                item_id,
                quantity,
                properties
            )

        elif destination_type == "lightning_rod":

            transfer, connection = transfer_input(
                local_input_slot,
                source_id,
                item_id,
                quantity,
                properties
            )

        elif destination_type == "terraformer":

            transfer, connection = destination_adapter.transfer(
                source,
                destination,
                destination_id,
                item_id,
                quantity,
                properties,
                local_input_slot=local_input_slot
            )

        elif destination_type == "waste_disposal":

            transfer, connection = destination_adapter.transfer(
                source,
                destination,
                destination_id,
                item_id,
                quantity,
                properties,
                local_input_slot=local_input_slot
            )

        elif destination_type == "dispenser":

            transfer, connection = destination_adapter.transfer(
                source,
                destination,
                destination_id,
                item_id,
                quantity,
                properties,
                local_input_slot=local_input_slot
            )

        else:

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


def resolve_drone_station_destination(
    source_id,
    item_id,
    quantity,
    properties=None
):

    if properties is not None:

        return None, make_result(
            False,
            "unsupported_source_properties",
            "Drone Station transfer supports properties=None only",
            source_id=source_id,
            item_id=item_id,
            properties=properties,
            requested=quantity
        )

    try:

        source = get_component(source_id)

    except Exception as error:

        return None, make_result(
            False,
            "source_read_error",
            str(error),
            source_id=source_id
        )

    if source is None:

        return None, make_result(
            False,
            "source_missing",
            "Drone Station source is unavailable",
            source_id=source_id
        )

    source_adapter = get_source_adapter(source)

    if source_adapter is None or source_adapter.name != "drone_station":

        return None, make_result(
            False,
            "unsupported_source",
            "Source is not a supported Drone Station",
            source_id=source_id
        )

    try:

        outpost = source.outpost
        outpost_id = outpost.id if outpost is not None else None

    except Exception as error:

        return None, make_result(
            False,
            "source_outpost_read_error",
            str(error),
            source_id=source_id,
            item_id=item_id
        )

    if not isinstance(outpost_id, str) or not outpost_id:

        return None, make_result(
            False,
            "source_outpost_missing",
            "Drone Station Outpost could not be resolved",
            source_id=source_id,
            item_id=item_id
        )

    source_error, source_details = validate_adapter(
        source_adapter,
        source,
        item_id,
        quantity,
        None,
        "source"
    )

    if source_error:
        return None, source_error

    try:

        # Allocate against both destination types in one snapshot.
        # Storage Manager keeps Warehouse priority for new variants
        # while checking existing variants across all storage locations.
        destination_result = get_destination(
            outpost_id,
            item_id,
            quantity,
            None,
            ("warehouse", "storage_bin")
        )

    except Exception as error:

        return None, make_result(
            False,
            "destination_manager_error",
            str(error),
            source_id=source_id,
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity
        )

    if not isinstance(destination_result, dict):

        return None, make_result(
            False,
            "invalid_destination_result",
            "Destination Manager returned an invalid result",
            source_id=source_id,
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity
        )

    allocated = destination_result.get("allocated", 0)
    unallocated = destination_result.get("unallocated", quantity)
    destinations = destination_result.get("destinations", [])

    if (
        not isinstance(allocated, int)
        or isinstance(allocated, bool)
        or allocated <= 0
    ):

        return None, make_result(
            False,
            "destination_unavailable",
            destination_result.get(
                "reason",
                "No Warehouse capacity available"
            ),
            source_id=source_id,
            outpost_id=outpost_id,
            item_id=item_id,
            properties=None,
            requested=quantity,
            allocated=allocated,
            unallocated=unallocated,
            source_count=source_details.get("source_count")
        )

    if (
        not isinstance(destinations, list)
        or len(destinations) != 1
    ):

        return None, make_result(
            False,
            "invalid_destination_allocation",
            "Expected exactly one Warehouse destination",
            source_id=source_id,
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity,
            allocated=allocated,
            unallocated=unallocated
        )

    destination = destinations[0]

    if destination.get("equipment_type") not in (
        "warehouse",
        "storage_bin",
    ):

        return None, make_result(
            False,
            "storage_destination_required",
            "Drone Station transfer requires a Warehouse or Storage Bin destination",
            source_id=source_id,
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity,
            allocated=allocated,
            unallocated=unallocated,
            destination=destination
        )

    destination_id = destination.get("equipment_id")

    if not destination_id:

        return None, make_result(
            False,
            "invalid_destination_equipment",
            "Destination equipment ID is missing",
            source_id=source_id,
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity,
            allocated=allocated,
            unallocated=unallocated
        )

    return {
        "source_id": source_id,
        "outpost_id": outpost_id,
        "destination_id": destination_id,
        "destination_type": destination.get("equipment_type"),
        "item_id": item_id,
        "properties": None,
        "requested": quantity,
        "allocated": allocated,
        "unallocated": unallocated,
        "destination_reason": destination_result.get("reason"),
        "slot_index": destination.get("slot_index"),
        "source_count": source_details.get("source_count"),
    }, None


def preflight_transfer_auto(
    source_id,
    item_id,
    quantity,
    properties=None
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

    if (
        not isinstance(source_id, str)
        or not source_id
        or not isinstance(item_id, str)
        or not item_id
    ):

        return make_result(
            False,
            "invalid_request",
            "Source and item IDs are required"
        )

    destination, destination_error = resolve_drone_station_destination(
        source_id,
        item_id,
        quantity,
        properties
    )

    if destination_error:
        return destination_error

    result = preflight_transfer(
        source_id,
        destination["destination_id"],
        item_id,
        destination["allocated"],
        None
    )

    result.update(destination)

    return result


def execute_transfer_auto(
    source_id,
    item_id,
    quantity,
    properties=None
):

    preflight = preflight_transfer_auto(
        source_id,
        item_id,
        quantity,
        properties
    )

    if not preflight.get("success"):
        return preflight

    result = execute_transfer(
        source_id,
        preflight["destination_id"],
        item_id,
        preflight["allocated"],
        None
    )

    result.update({
        "source_id": source_id,
        "outpost_id": preflight["outpost_id"],
        "destination_id": preflight["destination_id"],
        "destination_type": preflight["destination_type"],
        "item_id": item_id,
        "properties": None,
        "requested": quantity,
        "allocated": preflight["allocated"],
        "unallocated": preflight["unallocated"],
        "destination_reason": preflight["destination_reason"],
        "slot_index": preflight["slot_index"],
    })

    return result


def execute_drone_cargo_transfer_auto(
    source_id,
    item_id,
    quantity,
    properties=None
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

    if item_id not in RADIOACTIVE_ITEM_IDS or properties is not None:
        return make_result(
            False,
            "unsupported_item",
            "Drone Cargo radioactive transfer requires properties=None",
            item_id=item_id,
            properties=properties
        )

    source = get_component(source_id)

    if source is None:
        return make_result(
            False,
            "source_missing",
            "Drone Cargo source is unavailable",
            source_id=source_id
        )

    adapter = get_source_adapter(source)

    if adapter is None or adapter.name != "drone_cargo":
        return make_result(
            False,
            "unsupported_source",
            "Source is not Drone Cargo",
            source_id=source_id
        )

    station_id = source.current_station()
    station = get_component(station_id) if station_id else None
    outpost = get_value(station, "outpost")
    outpost_id = get_value(outpost, "id")

    if not outpost_id:
        return make_result(
            False,
            "source_outpost_missing",
            "Drone Cargo must be docked at an Outpost",
            source_id=source_id
        )

    allocation = get_destination(
        outpost_id,
        item_id,
        quantity,
        None,
        ("lead_cask",)
    )

    if not isinstance(allocation, dict):
        return make_result(
            False,
            "invalid_destination_result",
            "Destination Manager returned an invalid result",
            outpost_id=outpost_id,
            item_id=item_id
        )

    allocated = allocation.get("allocated", 0)
    destinations = allocation.get("destinations", [])

    if (
        not isinstance(allocated, int)
        or isinstance(allocated, bool)
        or allocated <= 0
        or allocated > quantity
        or len(destinations) != 1
        or destinations[0].get("equipment_type") != "lead_cask"
    ):
        return make_result(
            False,
            "destination_unavailable",
            allocation.get("reason", "No valid Lead Cask capacity available"),
            source_id=source_id,
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity,
            allocated=allocated
        )

    destination_id = destinations[0].get("equipment_id")

    if not destination_id:
        return make_result(
            False,
            "invalid_destination",
            "Lead Cask equipment ID is missing",
            outpost_id=outpost_id,
            item_id=item_id
        )

    result = execute_transfer(
        source_id,
        destination_id,
        item_id,
        allocated,
        None
    )

    result.update({
        "source_id": source_id,
        "outpost_id": outpost_id,
        "destination_id": destination_id,
        "destination_type": "lead_cask",
        "item_id": item_id,
        "requested": quantity,
        "allocated": allocated,
        "unallocated": allocation.get("unallocated", quantity - allocated),
    })

    return result


def resolve_pioneer_destination(
    outpost_id,
    item_id,
    quantity,
    properties=None
):

    try:

        result = get_destination(
            outpost_id,
            item_id,
            quantity,
            properties
        )

    except Exception as error:

        return None, make_result(
            False,
            "destination_manager_error",
            str(error),
            outpost_id=outpost_id,
            item_id=item_id,
            properties=properties,
            requested=quantity
        )

    if not isinstance(result, dict):

        return None, make_result(
            False,
            "invalid_destination_result",
            "Destination Manager returned an invalid result",
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity
        )

    allocated = result.get("allocated", 0)
    unallocated = result.get("unallocated", quantity)

    if (
        not isinstance(allocated, int)
        or isinstance(allocated, bool)
        or allocated <= 0
    ):

        return None, make_result(
            False,
            "destination_unavailable",
            result.get("reason", "No destination capacity available"),
            outpost_id=outpost_id,
            item_id=item_id,
            properties=properties,
            requested=quantity,
            allocated=allocated,
            unallocated=unallocated
        )

    destinations = result.get("destinations", [])

    if (
        not isinstance(destinations, list)
        or len(destinations) != 1
    ):

        return None, make_result(
            False,
            "invalid_destination_allocation",
            "Expected exactly one destination",
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity,
            allocated=allocated,
            unallocated=unallocated
        )

    destination = destinations[0]

    if destination.get("equipment_type") != "warehouse":

        return None, make_result(
            False,
            "warehouse_destination_required",
            "Pioneer delivery is restricted to Warehouse destinations",
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity,
            allocated=allocated,
            unallocated=unallocated,
            destination=destination
        )

    equipment_id = destination.get("equipment_id")

    if not equipment_id:

        return None, make_result(
            False,
            "invalid_destination_equipment",
            "Destination equipment ID is missing",
            outpost_id=outpost_id,
            item_id=item_id,
            requested=quantity,
            allocated=allocated,
            unallocated=unallocated
        )

    return {
        "outpost_id": outpost_id,
        "equipment_id": equipment_id,
        "equipment_type": "warehouse",
        "allocated": allocated,
        "unallocated": unallocated,
        "slot_index": destination.get("slot_index"),
        "reason": result.get("reason"),
        "destination_reason": destination.get("reason"),
    }, None


def inspect_pioneer_destination(
    outpost_id,
    item_id,
    properties=None
):

    try:

        snapshot = get_outposts_snapshot([outpost_id])

    except Exception as error:

        return None, make_result(
            False,
            "post_transfer_scan_error",
            str(error),
            outpost_id=outpost_id,
            item_id=item_id
        )

    if (
        not snapshot.get("success")
        or snapshot.get("errors")
    ):

        return None, make_result(
            False,
            "post_transfer_scan_error",
            "Inventory scan failed after Pioneer delivery",
            outpost_id=outpost_id,
            item_id=item_id,
            scan_errors=snapshot.get("errors", [])
        )

    if outpost_id not in snapshot.get("scanned_outposts", []):

        return None, make_result(
            False,
            "post_transfer_outpost_missing",
            "Destination outpost was not found after delivery",
            outpost_id=outpost_id,
            item_id=item_id
        )

    matching_locations = []
    matching_warehouse_slots = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != outpost_id:
            continue

        equipment_type = equipment.get("type")

        if equipment_type not in (
            "warehouse",
            "storage_bin",
        ):
            continue

        matching_stacks = []

        for stack in equipment.get("stacks", []):

            if (
                stack.get("item_id") == item_id
                and stack.get("properties") == properties
                and stack.get("count", 0) > 0
            ):
                matching_stacks.append(stack)

        if not matching_stacks:
            continue

        matching_locations.append(equipment.get("id"))

        if equipment_type == "warehouse":

            for stack in matching_stacks:

                matching_warehouse_slots.append({
                    "equipment_id": equipment.get("id"),
                    "slot_index": stack.get("slot_index"),
                    "count": stack.get("count", 0),
                })

    if len(matching_warehouse_slots) > 1:

        return None, make_result(
            False,
            "duplicate_material_variant_slots_detected",
            "Duplicate material variant slots detected after Pioneer delivery",
            outpost_id=outpost_id,
            item_id=item_id,
            properties=properties,
            matching_locations=matching_locations,
            matching_slots=matching_warehouse_slots,
            review_required=True
        )

    if len(matching_locations) > 1:

        return None, make_result(
            False,
            "multiple_material_locations_detected",
            "Material variant exists in multiple storage locations",
            outpost_id=outpost_id,
            item_id=item_id,
            properties=properties,
            matching_locations=matching_locations,
            review_required=True
        )

    return {
        "outpost_id": outpost_id,
        "item_id": item_id,
        "properties": properties,
        "matching_locations": matching_locations,
        "matching_slots": matching_warehouse_slots,
    }, None


def preflight_pioneer_delivery(
    outpost_id,
    item_id,
    quantity,
    pioneer_id=DEFAULT_PIONEER_ID,
    properties=None
):

    request_error = validate_request(
        pioneer_id,
        outpost_id,
        item_id,
        quantity
    )

    if request_error:
        return request_error

    destination, destination_error = resolve_pioneer_destination(
        outpost_id,
        item_id,
        quantity,
        properties
    )

    if destination_error:
        return destination_error

    allocated = destination["allocated"]

    result = preflight_transfer(
        pioneer_id,
        destination["equipment_id"],
        item_id,
        allocated,
        properties
    )

    result.update({
        "pioneer_id": pioneer_id,
        "outpost_id": outpost_id,
        "equipment_id": destination["equipment_id"],
        "item_id": item_id,
        "properties": properties,
        "requested": quantity,
        "allocated": allocated,
        "unallocated": destination["unallocated"],
        "slot_index": destination["slot_index"],
        "destination_reason": destination["destination_reason"],
    })

    return result


def execute_pioneer_delivery(
    outpost_id,
    item_id,
    quantity,
    pioneer_id=DEFAULT_PIONEER_ID,
    properties=None
):

    request_error = validate_request(
        pioneer_id,
        outpost_id,
        item_id,
        quantity
    )

    if request_error:
        return request_error

    destination, destination_error = resolve_pioneer_destination(
        outpost_id,
        item_id,
        quantity,
        properties
    )

    if destination_error:
        return destination_error

    allocated = destination["allocated"]
    equipment_id = destination["equipment_id"]

    result = execute_transfer(
        pioneer_id,
        equipment_id,
        item_id,
        allocated,
        properties
    )

    result.update({
        "pioneer_id": pioneer_id,
        "outpost_id": outpost_id,
        "equipment_id": equipment_id,
        "item_id": item_id,
        "properties": properties,
        "requested": quantity,
        "allocated": allocated,
        "unallocated": destination["unallocated"],
        "slot_index": destination["slot_index"],
        "destination_reason": destination["destination_reason"],
    })

    if not result.get("success"):
        return result

    inspection, inspection_error = inspect_pioneer_destination(
        outpost_id,
        item_id,
        properties
    )

    if inspection_error:

        result.update({
            "success": False,
            "status": inspection_error["status"],
            "message": inspection_error["message"],
            "post_transfer_verification": False,
            "review_required": True,
            "inspection_error": inspection_error,
        })

        return result

    result.update({
        "post_transfer_verification": True,
        "destination_inspection": inspection,
        "review_required": False,
    })

    return result
