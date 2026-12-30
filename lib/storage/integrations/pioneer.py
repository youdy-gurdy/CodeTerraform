# ==========================================
# STORAGE MANAGER
# PIONEER INTEGRATION v1.4
# DESIGN:
# - Deliver Pioneer cargo to the largest existing material Warehouse.
# - Pick up items from the least-stocked Warehouses first.
# - Stop when a transfer cannot be completed or verified.
# ==========================================

from storage.core.query import get_outposts_snapshot

from storage.logistics.transfer import (
    preflight_transfer,
    execute_transfer,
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

        current_cargo, status = get_pioneer_cargo(pioneer)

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


def get_outpost_warehouses(outpost_id):

    try:

        snapshot = get_outposts_snapshot([outpost_id])

    except Exception as error:

        return None, make_result(
            False,
            "inventory_scan_error",
            str(error),
            outpost_id=outpost_id
        )

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
    ):

        return None, make_result(
            False,
            "inventory_scan_error",
            "Inventory scan failed.",
            outpost_id=outpost_id,
            scan_errors=(
                snapshot.get("errors", [])
                if isinstance(snapshot, dict)
                else []
            )
        )

    if outpost_id not in snapshot.get("scanned_outposts", []):

        return None, make_result(
            False,
            "outpost_not_found",
            "Outpost was not found.",
            outpost_id=outpost_id
        )

    warehouses = [
        equipment
        for equipment in snapshot.get("equipment", [])
        if (
            equipment.get("outpost_id") == outpost_id
            and equipment.get("type") in ("warehouse", "large_warehouse")
        )
    ]

    return warehouses, None


def resolve_item_properties(stacks, item_id, properties):

    variants = []

    for stack in stacks:

        if (
            stack.get("item_id") != item_id
            or stack.get("count", 0) <= 0
        ):
            continue

        stack_properties = stack.get("properties")

        if stack_properties not in variants:
            variants.append(stack_properties)

    if properties is None:

        if len(variants) > 1:

            return None, make_result(
                False,
                "source_variant_ambiguous",
                "Multiple item property variants were found. Specify properties.",
                item_id=item_id,
                variants=variants
            )

        if not variants:

            return None, make_result(
                False,
                "source_item_not_found",
                "Item was not found in any Warehouse.",
                item_id=item_id
            )

        properties = variants[0]

    if properties not in variants:

        return None, make_result(
            False,
            "source_variant_not_found",
            "Requested item property variant was not found.",
            item_id=item_id,
            properties=properties
        )

    return properties, None


def resolve_source_warehouses(
    outpost_id,
    item_id,
    quantity,
    properties=None
):

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity <= 0
    ):

        return None, make_result(
            False,
            "invalid_quantity",
            "Quantity must be a positive integer.",
            quantity=quantity
        )

    warehouses, error = get_outpost_warehouses(outpost_id)

    if error:
        return None, error

    all_stacks = []

    for warehouse in warehouses:

        for stack in warehouse.get("stacks", []):

            if (
                stack.get("item_id") == item_id
                and stack.get("count", 0) > 0
            ):

                all_stacks.append({
                    "equipment_id": warehouse.get("id"),
                    "equipment_name": warehouse.get("name"),
                    "item_id": item_id,
                    "properties": stack.get("properties"),
                    "count": stack.get("count", 0),
                    "slot_index": stack.get("slot_index"),
                })

    resolved_properties, error = resolve_item_properties(
        all_stacks,
        item_id,
        properties
    )

    if error:
        return None, error

    matching = [
        stack
        for stack in all_stacks
        if stack["properties"] == resolved_properties
    ]

    locations = {}

    for stack in matching:

        equipment_id = stack["equipment_id"]

        locations.setdefault(
            equipment_id,
            []
        ).append(stack)

    for equipment_id, stacks in locations.items():

        if len(stacks) > 1:

            return None, make_result(
                False,
                "duplicate_source_slots",
                "Multiple matching item slots exist in one Warehouse.",
                outpost_id=outpost_id,
                item_id=item_id,
                properties=resolved_properties,
                equipment_id=equipment_id,
                matching_slots=stacks,
                review_required=True
            )

    sources = []

    for equipment_id, stacks in locations.items():

        stack = stacks[0]

        sources.append({
            "equipment_id": equipment_id,
            "equipment_name": stack["equipment_name"],
            "item_id": item_id,
            "properties": resolved_properties,
            "available": stack["count"],
            "slot_index": stack["slot_index"],
        })

    sources.sort(
        key=lambda source: (
            source["available"],
            source["equipment_id"]
        )
    )

    total_available = sum(
        source["available"]
        for source in sources
    )

    if total_available < quantity:

        return None, make_result(
            False,
            "insufficient_stock",
            "Total Warehouse stock is insufficient.",
            outpost_id=outpost_id,
            item_id=item_id,
            properties=resolved_properties,
            requested=quantity,
            total_available=total_available,
            sources=sources
        )

    remaining = quantity
    allocations = []

    for source in sources:

        if remaining <= 0:
            break

        allocated = min(
            remaining,
            source["available"]
        )

        allocation = dict(source)
        allocation["quantity"] = allocated

        allocations.append(allocation)

        remaining -= allocated

    return {
        "outpost_id": outpost_id,
        "item_id": item_id,
        "properties": resolved_properties,
        "requested": quantity,
        "total_available": total_available,
        "allocations": allocations,
    }, None


def resolve_source_warehouse(
    outpost_id,
    item_id,
    quantity,
    properties=None
):

    result, error = resolve_source_warehouses(
        outpost_id,
        item_id,
        quantity,
        properties
    )

    if error:
        return None, error

    if len(result["allocations"]) != 1:

        return None, make_result(
            False,
            "multiple_source_warehouses_required",
            "The requested quantity requires multiple Warehouses.",
            allocations=result["allocations"]
        )

    source = result["allocations"][0]

    source.update({
        "outpost_id": outpost_id,
        "requested": quantity,
    })

    return source, None


def validate_pioneer_space(pioneer, quantity):

    try:

        current_count = pioneer.cargo.count()
        capacity = pioneer.cargo.capacity()

    except Exception as error:

        return make_result(
            False,
            "cargo_capacity_error",
            str(error)
        )

    available = capacity - current_count

    if available < quantity:

        return make_result(
            False,
            "destination_insufficient_space",
            "Pioneer cargo capacity is insufficient.",
            cargo_count=current_count,
            cargo_capacity=capacity,
            cargo_space=available,
            requested=quantity
        )

    return make_result(
        True,
        "ready",
        "Pioneer cargo capacity verified.",
        cargo_count=current_count,
        cargo_capacity=capacity,
        cargo_space=available
    )


def preflight_pickup_from_outpost(
    outpost_id,
    item_id,
    quantity,
    pioneer_id=DEFAULT_PIONEER_ID,
    properties=None
):

    sources, error = resolve_source_warehouses(
        outpost_id,
        item_id,
        quantity,
        properties
    )

    if error:
        return error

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

        status = pioneer.status()

    except Exception as error:

        return make_result(
            False,
            "pioneer_status_error",
            str(error),
            pioneer_id=pioneer_id
        )

    if status != "idle":

        return make_result(
            False,
            "pioneer_not_idle",
            "Pioneer is not idle.",
            pioneer_id=pioneer_id,
            pioneer_status=status
        )

    capacity_check = validate_pioneer_space(
        pioneer,
        quantity
    )

    if not capacity_check.get("success"):
        return capacity_check

    checks = []

    for allocation in sources["allocations"]:

        result = preflight_transfer(
            allocation["equipment_id"],
            pioneer_id,
            item_id,
            allocation["quantity"],
            sources["properties"]
        )

        checks.append({
            "equipment_id": allocation["equipment_id"],
            "quantity": allocation["quantity"],
            "result": result,
        })

        if not result.get("success"):

            return make_result(
                False,
                result.get("status", "preflight_failed"),
                result.get("message", "Pickup preflight failed."),
                outpost_id=outpost_id,
                pioneer_id=pioneer_id,
                item_id=item_id,
                properties=sources["properties"],
                requested=quantity,
                checks=checks
            )

    return make_result(
        True,
        "ready",
        "Pickup preflight completed.",
        outpost_id=outpost_id,
        pioneer_id=pioneer_id,
        item_id=item_id,
        properties=sources["properties"],
        requested=quantity,
        allocations=sources["allocations"],
        checks=checks
    )


def pickup_from_outpost(
    outpost_id,
    item_id,
    quantity,
    pioneer_id=DEFAULT_PIONEER_ID,
    properties=None
):

    preflight = preflight_pickup_from_outpost(
        outpost_id,
        item_id,
        quantity,
        pioneer_id,
        properties
    )

    if not preflight.get("success"):
        return preflight

    results = []
    moved_total = 0

    for allocation in preflight["allocations"]:

        transfer = execute_transfer(
            allocation["equipment_id"],
            pioneer_id,
            item_id,
            allocation["quantity"],
            preflight["properties"]
        )

        results.append({
            "equipment_id": allocation["equipment_id"],
            "equipment_name": allocation["equipment_name"],
            "requested": allocation["quantity"],
            "transfer": transfer,
        })

        moved = transfer.get("moved", 0)

        if isinstance(moved, int) and not isinstance(moved, bool):
            moved_total += moved

        if not transfer.get("success"):

            return make_result(
                False,
                "pickup_stopped",
                "Pickup failed or could not be verified. Remaining sources were not processed.",
                outpost_id=outpost_id,
                pioneer_id=pioneer_id,
                item_id=item_id,
                properties=preflight["properties"],
                requested=quantity,
                moved=moved_total,
                remaining=quantity - moved_total,
                transfers=results,
                retry_required=False
            )

    if moved_total != quantity:

        return make_result(
            False,
            "pickup_incomplete",
            "The requested quantity was not fully transferred.",
            outpost_id=outpost_id,
            pioneer_id=pioneer_id,
            item_id=item_id,
            properties=preflight["properties"],
            requested=quantity,
            moved=moved_total,
            remaining=quantity - moved_total,
            transfers=results
        )

    return make_result(
        True,
        "completed",
        "Pickup completed from the selected Warehouses.",
        outpost_id=outpost_id,
        pioneer_id=pioneer_id,
        item_id=item_id,
        properties=preflight["properties"],
        requested=quantity,
        moved=moved_total,
        transfers=results
    )


def find_empty_destination(
    outpost_id,
    item_id,
    quantity,
    pioneer_id,
    properties,
    warehouses
):

    candidates = [
        warehouse
        for warehouse in warehouses
        if (
            warehouse.get("empty_slots", 0) > 0
            and warehouse.get("id")
        )
    ]

    candidates.sort(
        key=lambda warehouse: (
            -warehouse.get("count", 0),
            warehouse.get("id")
        )
    )

    if not candidates:

        return make_result(
            False,
            "destination_item_not_found",
            "No existing item variant or empty Warehouse slot was found.",
            outpost_id=outpost_id,
            item_id=item_id,
            properties=properties
        )

    checks = []

    for warehouse in candidates:

        result = preflight_transfer(
            pioneer_id,
            warehouse["id"],
            item_id,
            quantity,
            properties
        )

        checks.append({
            "equipment_id": warehouse["id"],
            "equipment_name": warehouse.get("name"),
            "result": result,
        })

        if result.get("success"):

            return make_result(
                True,
                "ready",
                "Empty Warehouse selected after capacity validation.",
                outpost_id=outpost_id,
                item_id=item_id,
                properties=properties,
                equipment_id=warehouse["id"],
                equipment_name=warehouse.get("name"),
                equipment_type=warehouse.get("type", "warehouse"),
                allocated=quantity,
                unallocated=0,
                existing_count=warehouse.get("count", 0),
                available_space=warehouse.get("space", 0),
                empty_slot_fallback=True,
                checks=checks
            )

    last_result = checks[-1]["result"]

    return make_result(
        False,
        last_result.get("status", "destination_capacity_insufficient"),
        last_result.get(
            "message",
            "No empty Warehouse could accept the full quantity."
        ),
        outpost_id=outpost_id,
        item_id=item_id,
        properties=properties,
        requested=quantity,
        empty_slot_fallback=True,
        checks=checks
    )


def find_destination(
    outpost_id,
    item_id,
    quantity,
    properties=None,
    pioneer_id=DEFAULT_PIONEER_ID,
    destination_equipment_id=None
):

    warehouses, error = get_outpost_warehouses(outpost_id)

    if error:
        return error

    if destination_equipment_id is not None:

        warehouses = [
            warehouse
            for warehouse in warehouses
            if warehouse.get("id") == destination_equipment_id
        ]

        if not warehouses:

            return make_result(
                False,
                "destination_warehouse_missing",
                "The selected destination Warehouse was not found in this Outpost.",
                outpost_id=outpost_id,
                equipment_id=destination_equipment_id
            )

    matching = []

    for warehouse in warehouses:

        stacks = [
            stack
            for stack in warehouse.get("stacks", [])
            if (
                stack.get("item_id") == item_id
                and stack.get("count", 0) > 0
            )
        ]

        if len(stacks) > 1:

            return make_result(
                False,
                "duplicate_destination_slots",
                "Multiple matching item slots exist in one Warehouse.",
                equipment_id=warehouse.get("id"),
                item_id=item_id,
                review_required=True
            )

        for stack in stacks:

            matching.append({
                "equipment_id": warehouse.get("id"),
                "equipment_name": warehouse.get("name"),
                "equipment_type": warehouse.get("type", "warehouse"),
                "item_id": item_id,
                "properties": stack.get("properties"),
                "count": stack.get("count", 0),
                "capacity": stack.get("capacity", 0),
                "slot_index": stack.get("slot_index"),
            })

    item_stacks = [
        entry
        for entry in matching
        if entry["count"] > 0
    ]

    if not item_stacks:

        return find_empty_destination(
            outpost_id,
            item_id,
            quantity,
            pioneer_id,
            properties,
            warehouses
        )

    resolved_properties, error = resolve_item_properties(
        matching,
        item_id,
        properties
    )

    if error:

        if (
            properties is not None
            and error.get("status") == "source_variant_not_found"
        ):

            return find_empty_destination(
                outpost_id,
                item_id,
                quantity,
                pioneer_id,
                properties,
                warehouses
            )

        return make_result(
            False,
            "destination_item_not_found",
            "No existing Warehouse contains this item variant.",
            outpost_id=outpost_id,
            item_id=item_id,
            properties=properties
        )

    candidates = [
        entry
        for entry in matching
        if entry["properties"] == resolved_properties
    ]

    if not candidates:

        return make_result(
            False,
            "destination_item_not_found",
            "No existing Warehouse contains this item variant.",
            outpost_id=outpost_id,
            item_id=item_id,
            properties=resolved_properties
        )

    candidates.sort(
        key=lambda entry: (
            -entry["count"],
            entry["equipment_id"]
        )
    )

    destination = candidates[0]

    available = max(
        0,
        destination["capacity"] - destination["count"]
    )

    if available < quantity:

        return make_result(
            False,
            "destination_capacity_insufficient",
            "The Warehouse with the largest existing stock cannot hold the full quantity. Other Warehouses will not be used.",
            outpost_id=outpost_id,
            item_id=item_id,
            properties=resolved_properties,
            requested=quantity,
            allocated=available,
            unallocated=quantity - available,
            equipment_id=destination["equipment_id"],
            equipment_name=destination["equipment_name"],
            available_space=available,
            existing_count=destination["count"]
        )

    return make_result(
        True,
        "ready",
        "Destination Warehouse selected.",
        outpost_id=outpost_id,
        item_id=item_id,
        properties=resolved_properties,
        equipment_id=destination["equipment_id"],
        equipment_name=destination["equipment_name"],
        equipment_type=destination["equipment_type"],
        allocated=quantity,
        unallocated=0,
        slot_index=destination["slot_index"],
        existing_count=destination["count"],
        available_space=available
    )


def preflight_pioneer_delivery(
    outpost_id,
    item_id,
    quantity,
    pioneer_id=DEFAULT_PIONEER_ID,
    properties=None,
    destination_equipment_id=None
):

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity <= 0
    ):

        return make_result(
            False,
            "invalid_quantity",
            "Quantity must be a positive integer."
        )

    try:

        pioneer = get_component(pioneer_id)

    except Exception as error:

        return make_result(
            False,
            "pioneer_lookup_error",
            str(error)
        )

    if pioneer is None:

        return make_result(
            False,
            "pioneer_missing",
            "Pioneer not found."
        )

    try:

        status = pioneer.status()

    except Exception as error:

        return make_result(
            False,
            "pioneer_status_error",
            str(error)
        )

    if status != "idle":

        return make_result(
            False,
            "pioneer_not_idle",
            "Pioneer is not idle.",
            pioneer_status=status
        )

    validation = revalidate_cargo(
        pioneer,
        item_id,
        quantity,
        properties
    )

    if not validation.get("success"):
        return validation

    destination = find_destination(
        outpost_id,
        item_id,
        quantity,
        properties,
        pioneer_id,
        destination_equipment_id
    )

    if not destination.get("success"):
        return destination

    result = preflight_transfer(
        pioneer_id,
        destination["equipment_id"],
        item_id,
        quantity,
        properties
    )

    result.update({
        "outpost_id": outpost_id,
        "pioneer_id": pioneer_id,
        "equipment_id": destination["equipment_id"],
        "item_id": item_id,
        "properties": properties,
        "requested": quantity,
    })

    return result


def execute_pioneer_delivery(
    outpost_id,
    item_id,
    quantity,
    pioneer_id=DEFAULT_PIONEER_ID,
    properties=None,
    destination_equipment_id=None
):

    preflight = preflight_pioneer_delivery(
        outpost_id,
        item_id,
        quantity,
        pioneer_id,
        properties,
        destination_equipment_id
    )

    if not preflight.get("success"):
        return preflight

    equipment_id = preflight["equipment_id"]

    transfer = execute_transfer(
        pioneer_id,
        equipment_id,
        item_id,
        quantity,
        properties
    )

    transfer.update({
        "outpost_id": outpost_id,
        "pioneer_id": pioneer_id,
        "equipment_id": equipment_id,
        "item_id": item_id,
        "properties": properties,
        "requested": quantity,
    })

    return transfer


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

        status = pioneer.status()

    except Exception as error:

        return make_result(
            False,
            "pioneer_status_error",
            str(error),
            pioneer_id=pioneer_id
        )

    if status != "idle":

        return make_result(
            False,
            "pioneer_not_idle",
            "Pioneer is not idle.",
            pioneer_id=pioneer_id,
            pioneer_status=status
        )

    try:

        cargo, cargo_status = get_pioneer_cargo(pioneer)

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
                validation["status"],
                validation["message"],
                pioneer_id=pioneer_id,
                items=results,
                failed_item=item_id,
                failed_properties=properties
            )

        transfer = execute_pioneer_delivery(
            outpost_id,
            item_id,
            quantity,
            pioneer_id=pioneer_id,
            properties=properties
        )

        results.append({
            "item_id": item_id,
            "properties": properties,
            "quantity": quantity,
            "outpost_id": outpost_id,
            "equipment_id": transfer.get("equipment_id"),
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
                retry_required=False
            )

    return make_result(
        True,
        "completed",
        "All Pioneer cargo variants were delivered.",
        pioneer_id=pioneer_id,
        items=results
    )