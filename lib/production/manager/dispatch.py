# ==========================================
# PRODUCTION
# DISPATCH v1.9
# ==========================================

from storage.core.destinations import get_destination

from production.manager.inventory import get_item_storage


_destination_reservation_snapshot = None
_reserved_destination_slots = {}


def validate_recipe(recipe_data):

    if not isinstance(recipe_data, dict):
        return False

    recipe_id = recipe_data.get("recipe")
    inputs = recipe_data.get("inputs", {})
    fluid_inputs = recipe_data.get("fluid_inputs", {})
    output_count = recipe_data.get("output_count")

    if not recipe_id:
        return False

    if (
        not isinstance(inputs, dict)
        or not isinstance(fluid_inputs, dict)
        or (not inputs and not fluid_inputs)
    ):
        return False

    if (
        not isinstance(output_count, (int, float))
        or isinstance(output_count, bool)
        or output_count <= 0
    ):
        return False

    for material, amount in inputs.items():

        if not material:
            return False

        if (
            not isinstance(amount, (int, float))
            or isinstance(amount, bool)
            or amount <= 0
        ):
            return False

    for fluid, amount in fluid_inputs.items():

        if not fluid:
            return False

        if (
            not isinstance(amount, (int, float))
            or isinstance(amount, bool)
            or amount <= 0
        ):
            return False

    return True


def set_destination_cooldown(
    item_id,
    destination_retry_after,
    cycle,
    retry_delay
):

    destination_retry_after[item_id] = cycle + retry_delay


def is_destination_retry_ready(
    item_id,
    destination_retry_after,
    cycle
):

    retry_after = destination_retry_after.get(item_id)

    if retry_after is None:
        return True

    if cycle < retry_after:
        return False

    del destination_retry_after[item_id]

    return True


def clear_destination_cooldown(
    item_id,
    destination_retry_after
):

    destination_retry_after.pop(item_id, None)


def get_fabricator_capacity(machine):

    machine_object = machine.get("object")

    if machine_object is None:
        return 0

    try:

        capacity = machine_object.get_stockpile_capacity()
        used = machine_object.get_stockpile_used()

    except Exception as error:

        print(
            "FABRICATOR CAPACITY READ ERROR:",
            machine["id"],
            str(error)
        )

        return 0

    if (
        not isinstance(capacity, (int, float))
        or isinstance(capacity, bool)
        or not isinstance(used, (int, float))
        or isinstance(used, bool)
    ):
        return 0

    return max(0, capacity - used)


def get_fuel_assembler_capacity(machine):

    machine_object = machine.get("object")

    if machine_object is None:
        return 0

    try:
        stockpile = machine_object.get_stockpile() or {}
        used = sum(stockpile.values())

    except Exception as error:

        print(
            "FUEL ASSEMBLER CAPACITY READ ERROR:",
            machine["id"],
            str(error)
        )

        return 0

    if (
        not isinstance(used, (int, float))
        or isinstance(used, bool)
    ):
        return 0

    return max(0, 40 - used)


def get_machine_input_capacity(
    machine,
    worker_status,
    smelter_capacity
):

    if machine["type"] == "smelter":

        status = worker_status.get(
            machine["id"],
            {}
        ).get("data", {})

        current_input = status.get("input_count", 0)

        return max(
            0,
            smelter_capacity - current_input
        )

    if machine["type"] == "fuel_assembler":
        return get_fuel_assembler_capacity(machine)

    return get_fabricator_capacity(machine)


def calculate_batches(
    item_id,
    recipe_data,
    inventory,
    equipment,
    machine,
    worker_status,
    smelter_capacity,
    stop_threshold,
    reserved_output=None,
    storage_cache=None
):

    if not validate_recipe(recipe_data):
        return 0

    if reserved_output is None:
        reserved_output = {}

    reserved_quantity = reserved_output.get(item_id, 0)

    inputs = recipe_data.get("inputs", {})
    totals = inventory.get("material_totals", {})

    output_count = recipe_data.get("output_count", 1)

    storage = get_item_storage(
        item_id,
        equipment,
        storage_cache
    )

    if storage is None:

        if reserved_quantity > 0:
            return 0

        batches_needed = None

    else:

        current_count = storage.get("count", 0)
        storage_space = storage.get("space", 0)
        capacity = storage.get("capacity", 0)

        if capacity <= 0:
            return 0

        target_count = int(
            capacity * stop_threshold
        )

        needed_count = max(
            0,
            target_count
            - current_count
            - reserved_quantity
        )

        if needed_count <= 0:
            return 0

        available_storage_space = max(
            0,
            storage_space - reserved_quantity
        )

        if available_storage_space <= 0:
            return 0

        batches_needed = (
            needed_count + output_count - 1
        ) // output_count

        batches_by_storage = (
            available_storage_space // output_count
        )

        batches_needed = min(
            batches_needed,
            batches_by_storage
        )

    if not inputs:

        if batches_needed is None:
            return 0

        return max(0, int(batches_needed))

    if batches_needed is not None and batches_needed <= 0:
        return 0

    available_machine_space = get_machine_input_capacity(
        machine,
        worker_status,
        smelter_capacity
    )

    input_per_batch = sum(inputs.values())

    if input_per_batch <= 0:
        return 0

    batches_by_machine = (
        available_machine_space // input_per_batch
    )

    batches_by_material = None

    for material, required in inputs.items():

        available = totals.get(material, 0)
        possible = available // required

        if batches_by_material is None:
            batches_by_material = possible
        else:
            batches_by_material = min(
                batches_by_material,
                possible
            )

    if batches_by_material is None:
        return 0

    if batches_needed is None:

        batches = min(
            batches_by_machine,
            batches_by_material
        )

    else:

        batches = min(
            batches_needed,
            batches_by_machine,
            batches_by_material
        )

    return max(0, int(batches))


def get_machine_recipe(
    machine,
    item_id,
    smelter_recipes,
    fabricator_recipes,
    fuel_assembler_recipes=None
):

    if machine["type"] == "smelter":
        return smelter_recipes.get(item_id)

    if machine["type"] == "fabricator":
        return fabricator_recipes.get(item_id)

    if machine["type"] == "fuel_assembler":
        return (fuel_assembler_recipes or {}).get(item_id)

    return None


def select_task(
    inventory,
    equipment,
    machine,
    active_items,
    target_items,
    reserved_output,
    destination_retry_after,
    worker_status,
    smelter_recipes,
    fabricator_recipes,
    cycle,
    smelter_capacity,
    start_threshold,
    stop_threshold,
    storage_cache=None,
    fuel_assembler_recipes=None
):

    candidates = []

    for item_id in active_items:

        if not is_destination_retry_ready(
            item_id,
            destination_retry_after,
            cycle
        ):
            continue

        if item_id not in target_items:
            continue

        recipe_data = get_machine_recipe(
            machine,
            item_id,
            smelter_recipes,
            fabricator_recipes,
            fuel_assembler_recipes
        )

        if recipe_data is None:
            continue

        if not validate_recipe(recipe_data):
            continue

        storage = get_item_storage(
            item_id,
            equipment,
            storage_cache
        )

        if storage is None:
            fill = -1.0

        else:

            capacity = storage.get("capacity", 0)

            if capacity <= 0:
                continue

            fill = storage.get("count", 0) / capacity

            if fill >= stop_threshold:
                target_items.discard(item_id)
                continue

        batches = calculate_batches(
            item_id,
            recipe_data,
            inventory,
            equipment,
            machine,
            worker_status,
            smelter_capacity,
            stop_threshold,
            reserved_output,
            storage_cache
        )

        if batches <= 0:
            continue

        candidates.append({
            "item": item_id,
            "fill": fill,
            "recipe": recipe_data["recipe"],
            "recipe_data": recipe_data,
            "machine": machine,
            "count": batches,
        })

    candidates.sort(
        key=lambda item: item["fill"]
    )

    if not candidates:
        return None

    return candidates[0]


def select_manual_task(
    order,
    inventory,
    equipment,
    machine,
    worker_status,
    smelter_capacity,
    active_requests,
    reserved_output,
    storage_cache=None
):

    if order["cancelled"]:
        return None

    item_id = order["item"]

    recipe_data = get_machine_recipe(
        machine,
        item_id,
        inventory.get("smelter_recipes", {}),
        inventory.get("fabricator_recipes", {}),
        inventory.get("fuel_assembler_recipes", {})
    )

    if recipe_data is None or not validate_recipe(recipe_data):
        return None

    output_count = recipe_data["output_count"]

    if order["planned_quantity"] is None:

        batches_needed = (
            order["requested_quantity"] + output_count - 1
        ) // output_count

        order["planned_quantity"] = (
            batches_needed * output_count
        )

    in_flight = 0

    for request in active_requests.values():

        if request.get("order_id") == order["order_id"]:
            in_flight += request.get("expected_output", 0)

    outstanding = (
        order["planned_quantity"]
        - order["delivered_quantity"]
        - in_flight
    )

    if outstanding <= 0:
        return None

    batches_needed = (
        outstanding + output_count - 1
    ) // output_count

    totals = inventory.get("material_totals", {})

    input_per_batch = sum(
        recipe_data["inputs"].values()
    )

    if input_per_batch <= 0:
        return None

    machine_space = get_machine_input_capacity(
        machine,
        worker_status,
        smelter_capacity
    )

    batches_by_machine = (
        machine_space // input_per_batch
    )

    batches_by_material = batches_needed

    for material, required in recipe_data["inputs"].items():

        available = totals.get(material, 0)
        possible = available // required

        batches_by_material = min(
            batches_by_material,
            possible
        )

    storage = get_item_storage(
        item_id,
        equipment,
        storage_cache
    )

    if storage is not None:

        available_output_space = max(
            0,
            storage["space"] - reserved_output.get(item_id, 0)
        )

        batches_by_storage = (
            available_output_space // output_count
        )

    else:
        batches_by_storage = batches_needed

    batches = min(
        batches_needed,
        batches_by_machine,
        batches_by_material,
        batches_by_storage
    )

    batches = max(0, int(batches))

    if batches <= 0:
        return None

    return {
        "item": item_id,
        "fill": None,
        "recipe": recipe_data["recipe"],
        "recipe_data": recipe_data,
        "machine": machine,
        "count": batches,
        "order_id": order["order_id"],
        "manual": True,
    }


def check_output_destination(
    outpost_id,
    item_id,
    quantity,
    snapshot=None,
    reserved_slots=None
):

    try:

        result = get_destination(
            outpost_id,
            item_id,
            quantity,
            snapshot=snapshot,
            reserved_slots=reserved_slots
        )

    except Exception as error:

        print(
            "DESTINATION CHECK ERROR:",
            item_id,
            str(error)
        )

        return None

    if not isinstance(result, dict):
        return None

    allocated = result.get("allocated", 0)
    unallocated = result.get("unallocated", quantity)

    if (
        not isinstance(allocated, (int, float))
        or isinstance(allocated, bool)
        or not isinstance(unallocated, (int, float))
        or isinstance(unallocated, bool)
    ):
        return None

    if allocated <= 0:
        return None

    destinations = result.get("destinations", [])

    if not isinstance(destinations, list) or not destinations:
        return None

    destination = destinations[0]
    equipment_id = destination.get("equipment_id")

    if not equipment_id:
        return None

    return {
        "equipment_id": equipment_id,
        "quantity": allocated,
        "slot_count": destination.get("slot_count", 0),
    }


def create_request_id(
    clock,
    request_counter
):

    request_counter += 1

    request_id = (
        "production_"
        + str(clock.get_day())
        + "_"
        + str(clock.tick())
        + "_"
        + str(request_counter)
    )

    return request_id, request_counter


def dispatch_task(
    task,
    comms,
    clock,
    outpost_id,
    command_prefix,
    active_requests,
    destination_retry_after,
    cycle,
    retry_delay,
    request_counter,
    snapshot=None
):

    machine_id = task["machine"]["id"]
    item_id = task["item"]
    recipe_data = task["recipe_data"]

    batch_count = task.get("count", 1)

    if (
        not isinstance(batch_count, int)
        or isinstance(batch_count, bool)
        or batch_count <= 0
    ):

        print(
            "INVALID BATCH COUNT:",
            batch_count
        )

        return False, request_counter

    global _destination_reservation_snapshot
    global _reserved_destination_slots

    if snapshot is not _destination_reservation_snapshot:
        _destination_reservation_snapshot = snapshot
        _reserved_destination_slots = {}

    output_per_batch = recipe_data["output_count"]
    requested_quantity = output_per_batch * batch_count

    destination = check_output_destination(
        outpost_id,
        item_id,
        requested_quantity,
        snapshot,
        _reserved_destination_slots
    )

    if destination is not None:
        batch_count = min(
            batch_count,
            int(destination["quantity"] // output_per_batch)
        )

    if batch_count <= 0 or destination is None:

        set_destination_cooldown(
            item_id,
            destination_retry_after,
            cycle,
            retry_delay
        )

        return False, request_counter

    quantity = output_per_batch * batch_count
    destination["quantity"] = quantity

    task["count"] = batch_count

    request_id, request_counter = create_request_id(
        clock,
        request_counter
    )

    command = {
        "request_id": request_id,
        "action": "produce",
        "recipe_id": task["recipe"],
        "count": batch_count,
        "outpost_id": outpost_id,
    }

    try:

        result = comms.send(
            command_prefix + machine_id,
            command
        )

    except Exception as error:

        print(
            "MESSAGE ERROR:",
            str(error)
        )

        result = None

    if result is None:

        print("COMMAND SEND FAILED")

        set_destination_cooldown(
            item_id,
            destination_retry_after,
            cycle,
            retry_delay
        )

        return False, request_counter

    send_status = getattr(
        result,
        "status",
        None
    )

    if send_status not in (None, "ok"):

        print(
            "COMMAND SEND FAILED:",
            send_status
        )

        set_destination_cooldown(
            item_id,
            destination_retry_after,
            cycle,
            retry_delay
        )

        return False, request_counter

    request = {
        "request_id": request_id,
        "machine_id": machine_id,
        "machine_type": task["machine"]["type"],
        "item": item_id,
        "count": batch_count,
        "expected_output": quantity,
        "reserved_inputs": {
            material: required * batch_count
            for material, required in recipe_data["inputs"].items()
        },
        "destination_equipment": destination["equipment_id"],
        "pending_destination_check": False,
        "dispatch_cycle": cycle,
        "accepted": False,
    }

    if task.get("order_id") is not None:
        request["order_id"] = task["order_id"]

    active_requests[machine_id] = request

    if destination["slot_count"] > 0:

        equipment_id = destination["equipment_id"]

        _reserved_destination_slots[equipment_id] = (
            _reserved_destination_slots.get(equipment_id, 0)
            + destination["slot_count"]
        )

    clear_destination_cooldown(
        item_id,
        destination_retry_after
    )

    print(
        "TASK DISPATCHED:",
        "REQUEST =", request_id,
        "ITEM =", item_id,
        "MACHINE =", machine_id,
        "TYPE =", task["machine"]["type"],
        "BATCHES =", batch_count,
        "OUTPUT =", quantity,
        "MANUAL ORDER =", task.get("order_id"),
        "DESTINATION PREFLIGHT =", destination["equipment_id"]
    )

    return True, request_counter