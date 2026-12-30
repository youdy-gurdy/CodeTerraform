# ==========================================
# BIO LAB ROUTING
# STORAGE, PROCESSOR AND EXCHANGE ROUTING
# ==========================================

from storage.core.query import get_outposts_snapshot
from storage.logistics.transfer import execute_transfer
from bio_exchange.orders import get_remaining_requirements


# ==========================================
# HELPERS
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_stack_count(stacks, item_id):

    total = 0

    for stack in stacks:

        if stack.id == item_id and stack.count > 0:
            total += stack.count

    return total


def get_exchange_input_count(exchange, item_id):

    stacks = exchange.input.stacks()

    return get_stack_count(
        stacks,
        item_id
    )


def resolve_one(lab, building_type, label):

    refs = lab.outpost.buildings(building_type)

    if len(refs) != 1:

        print(label, "COUNT:", len(refs))
        return None

    component = get_component(refs[0].id)

    if component is None:

        print(
            label,
            "COMPONENT UNAVAILABLE:",
            refs[0].id
        )

        return None

    print(label + ":", component.id)

    return component


# ==========================================
# STORAGE MANAGER
# ==========================================

def get_local_warehouses(lab):

    outpost_id = lab.outpost.id

    try:

        snapshot = get_outposts_snapshot([
            outpost_id
        ])

    except Exception as error:

        print(
            "WAREHOUSE INVENTORY QUERY FAILED:",
            str(error)
        )

        return []

    if not snapshot.get("success", False):

        print(
            "WAREHOUSE INVENTORY QUERY FAILED:",
            snapshot.get("errors", [])
        )

        return []

    if outpost_id not in snapshot.get("scanned_outposts", []):

        print(
            "WAREHOUSE OUTPOST NOT SCANNED:",
            outpost_id
        )

        return []

    warehouses = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != outpost_id:
            continue

        equipment_type = equipment.get("type")

        if equipment_type not in (
            "warehouse",
            "large_warehouse",
        ):
            continue

        warehouse_id = equipment.get("id")

        if not warehouse_id:
            continue

        warehouse = get_component(warehouse_id)

        if warehouse is None:

            print(
                "WAREHOUSE COMPONENT UNAVAILABLE:",
                warehouse_id
            )

            continue

        warehouses.append(warehouse)

        print(
            "WAREHOUSE FOUND:",
            warehouse.id,
            "TYPE:",
            equipment_type
        )

    print(
        "LOCAL WAREHOUSE COUNT:",
        len(warehouses),
        "OUTPOST:",
        outpost_id
    )

    return warehouses


# ==========================================
# WAREHOUSE -> BIO LAB
# ==========================================

def transfer_reagent_to_lab(lab, reagent_id, quantity):

    warehouses = get_local_warehouses(lab)

    for warehouse in warehouses:

        result = execute_transfer(
            warehouse.id,
            lab.id,
            reagent_id,
            quantity,
            None
        )

        if (
            result.get("success")
            and result.get("status") == "completed"
            and result.get("moved") == quantity
        ):

            print(
                "REAGENT TRANSFERRED:",
                reagent_id,
                quantity,
                "FROM:",
                warehouse.id
            )

            return True

        print(
            "REAGENT TRANSFER FAILED:",
            reagent_id,
            "WAREHOUSE:",
            warehouse.id,
            "STATUS:",
            result.get("status"),
            "MOVED:",
            result.get("moved"),
            "MESSAGE:",
            result.get("message"),
            "TRANSFER STATUS:",
            result.get("transfer_status"),
            "TRANSFER MESSAGE:",
            result.get("transfer_message")
        )

    print(
        "REAGENT UNAVAILABLE:",
        reagent_id,
        quantity
    )

    return False


# ==========================================
# BIO CASTER MATERIAL INVENTORY
# ==========================================

def transfer_caster_materials_to_input(
    lab,
    caster,
    required_materials
):

    warehouses = get_local_warehouses(lab)

    try:

        input_stacks = caster.input.stacks()
        chamber_materials = caster.materials()

    except Exception as error:

        print(
            "CASTER MATERIAL STATE READ FAILED:",
            str(error)
        )

        return None

    if not isinstance(chamber_materials, dict):
        return None

    failed_items = []

    for item_id, required_quantity in required_materials.items():

        buffered = get_stack_count(
            input_stacks,
            item_id
        )

        loaded = chamber_materials.get(
            item_id,
            0
        )

        if (
            not isinstance(loaded, int)
            or isinstance(loaded, bool)
            or loaded < 0
        ):
            return None

        needed = max(
            0,
            required_quantity - buffered - loaded
        )

        if needed <= 0:
            continue

        original_needed = needed

        for warehouse in warehouses:

            if needed <= 0:
                break

            try:

                source_count = get_stack_count(
                    warehouse.stacks(),
                    item_id
                )

            except Exception as error:

                print(
                    "CASTER MATERIAL SOURCE READ FAILED:",
                    warehouse.id,
                    item_id,
                    str(error)
                )

                continue

            quantity = min(
                needed,
                source_count
            )

            if quantity <= 0:
                continue

            result = execute_transfer(
                warehouse.id,
                caster.id,
                item_id,
                quantity,
                None
            )

            if (
                result.get("success")
                and result.get("status") == "completed"
                and result.get("moved") == quantity
            ):

                needed -= quantity

                print(
                    "CASTER MATERIAL TRANSFERRED:",
                    item_id,
                    quantity,
                    "FROM:",
                    warehouse.id,
                    "TO:",
                    caster.id
                )

            else:

                print(
                    "CASTER MATERIAL TRANSFER FAILED:",
                    item_id,
                    "QUANTITY:",
                    quantity,
                    "WAREHOUSE:",
                    warehouse.id,
                    "STATUS:",
                    result.get("status"),
                    "MOVED:",
                    result.get("moved"),
                    "MESSAGE:",
                    result.get("message")
                )

        if needed > 0:

            failed_items.append(item_id)

            print(
                "CASTER MATERIAL TRANSFER INCOMPLETE:",
                item_id,
                "REQUIRED:",
                original_needed,
                "UNTRANSFERRED:",
                needed
            )

    return failed_items


def get_caster_material_inventory(lab, caster, item_ids):

    warehouses = get_local_warehouses(lab)

    totals = {
        item_id: 0
        for item_id in item_ids
    }

    try:

        for warehouse in warehouses:

            stacks = warehouse.stacks()

            for item_id in item_ids:
                totals[item_id] += get_stack_count(
                    stacks,
                    item_id
                )

        input_stacks = caster.input.stacks()
        chamber_materials = caster.materials()

    except Exception as error:

        print(
            "CASTER MATERIAL INVENTORY READ FAILED:",
            str(error)
        )

        return None

    if not isinstance(chamber_materials, dict):
        return None

    for item_id in item_ids:

        buffered = get_stack_count(
            input_stacks,
            item_id
        )

        loaded = chamber_materials.get(
            item_id,
            0
        )

        if (
            not isinstance(loaded, int)
            or isinstance(loaded, bool)
            or loaded < 0
        ):
            return None

        totals[item_id] += buffered + loaded

    return totals


# ==========================================
# LAB OUTPUT TRANSFER
# ==========================================

def transfer_output(lab, destination, fragment_id, stacks=None):

    if stacks is None:

        try:

            stacks = lab.output.stacks()

        except Exception as error:

            print(
                "BIO LAB OUTPUT READ FAILED:",
                str(error)
            )

            return "output_read_error"

    for stack in stacks:

        if stack.id != fragment_id:
            continue

        if stack.count <= 0:
            continue

        try:

            connected_id = lab.output.connected_id()

        except Exception as error:

            print(
                "BIO LAB OUTPUT CONNECTION CHECK FAILED:",
                str(error)
            )

            return "connection_check_error"

        if connected_id != destination.id:

            connection = lab.output.connect(destination.id)

            if connection.status != "ok":
                return "connection_" + str(connection.status)

            if lab.output.connected_id() != destination.id:
                return "connection_mismatch"

        result = lab.output.send(
            fragment_id,
            1,
            stack.properties,
            "exact"
        )

        print(
            "SAMPLE ROUTE:",
            fragment_id,
            "DESTINATION:",
            destination.id,
            "RESULT:",
            result.status
        )

        return result.status

    return "no_matching_output"


# ==========================================
# VOLCANIC CASTER ROUTING
# ==========================================

def get_volcanic_caster_targets(caster, remaining):

    targets = []

    for output_id, quantity in remaining.items():

        if quantity <= 0:
            continue

        try:
            recipe = caster.find_recipe(output_id)

        except Exception as error:

            print(
                "CASTER RECIPE LOOKUP FAILED:",
                output_id,
                str(error)
            )

            return None

        if recipe is not None:
            targets.append(output_id)

    return targets


def is_volcanic_sample_required(
    exchange,
    caster,
    fragment_id
):

    if caster is None:
        return None

    order = exchange.active_order()

    if order is None:
        return False

    remaining = get_remaining_requirements(order)

    try:

        caster_targets = get_volcanic_caster_targets(
            caster,
            remaining
        )

        if caster_targets is None:
            return None

        current_recipe = caster.recipe()
        current_raw = caster.required_fragment()

    except Exception as error:

        print(
            "CASTER REQUIREMENT CHECK FAILED:",
            str(error)
        )

        return None

    return (
        current_recipe in caster_targets
        and current_raw == fragment_id
    )


def route_volcanic_sample(
    lab,
    exchange,
    caster,
    fragment_id,
    comms,
    poll_interval,
    result_timeout,
    output_stacks=None
):

    if caster is None:
        return "caster_unavailable"

    order = exchange.active_order()

    if order is None:
        return "no_active_order"

    remaining = get_remaining_requirements(order)

    if not remaining:
        return "fragment_not_required"

    try:

        current_recipe = caster.recipe()
        current_raw = caster.required_fragment()
        chamber_fragment = caster.fragment()
        input_stacks = caster.input.stacks()

    except Exception:
        return "caster_state_unavailable"

    caster_targets = get_volcanic_caster_targets(
        caster,
        remaining
    )

    if caster_targets is None:
        return "caster_recipe_state_unavailable"

    # A raw fragment already selected by the active Caster recipe
    # must never be sent directly to Exchange.
    if (
        current_recipe in caster_targets
        and current_raw == fragment_id
    ):

        if chamber_fragment is not None:
            return "caster_busy"

        if get_stack_count(input_stacks, fragment_id) > 0:
            return "caster_input_pending"

        return transfer_output(
            lab,
            caster,
            fragment_id,
            output_stacks
        )

    # Materials that are themselves order outputs and have no
    # Caster recipe can bypass the Caster.
    # Recipe lookup failure must never be treated as no recipe.
    if remaining.get(fragment_id, 0) > 0:

        try:
            direct_recipe = caster.find_recipe(fragment_id)

        except Exception as error:

            print(
                "CASTER DIRECT RECIPE LOOKUP FAILED:",
                fragment_id,
                str(error)
            )

            return "caster_recipe_state_unavailable"

        if direct_recipe is None:
            return transfer_output(
                lab,
                exchange,
                fragment_id,
                output_stacks
            )

    # A different recipe cannot be selected while the chamber or
    # input queue still contains material.
    if chamber_fragment is not None:
        return "caster_busy"

    if any(
        stack.count > 0
        for stack in input_stacks
    ):
        return "caster_input_pending"

    # Try the active order's Caster recipes and compare the raw
    # fragment required by each selected recipe.
    for target_recipe in caster_targets:

        if current_recipe != target_recipe:

            if comms is None:
                return "caster_recipe_unavailable"

            recipe_status = request_caster_recipe(
                lab,
                caster,
                target_recipe,
                comms,
                poll_interval,
                result_timeout
            )

            if recipe_status != "ok":
                return "caster_recipe_" + str(recipe_status)

            try:
                current_recipe = caster.recipe()
                current_raw = caster.required_fragment()
            except Exception:
                return "caster_state_unavailable"

        if current_recipe != target_recipe:
            continue

        if current_raw != fragment_id:
            continue

        try:
            chamber_fragment = caster.fragment()
            input_stacks = caster.input.stacks()
        except Exception:
            return "caster_state_unavailable"

        if chamber_fragment is not None:
            return "caster_busy"

        if get_stack_count(input_stacks, fragment_id) > 0:
            return "caster_input_pending"

        return transfer_output(
            lab,
            caster,
            fragment_id,
            output_stacks
        )

    return "fragment_not_required"


# ==========================================
# BIOME-SPECIFIC SAMPLE ROUTING
# ==========================================

def route_extracted_sample(
    lab,
    exchange,
    luminizer,
    conditioner,
    dna_sequencer,
    fragment_id,
    caster=None,
    output_stacks=None,
    comms=None,
    poll_interval=5,
    result_timeout=120
):

    biome = lab.outpost.biome

    if biome == "deep":

        if conditioner is None:
            return "conditioner_unavailable"

        return transfer_output(
            lab,
            conditioner,
            fragment_id,
            output_stacks
        )

    if biome == "geothermal":

        order = exchange.active_order()

        if order is None:
            return "no_active_order"

        remaining = get_remaining_requirements(order)

        if remaining.get(fragment_id, 0) <= 0:
            return "fragment_not_required"

        required_genes = getattr(
            order,
            "required_genes",
            None
        )

        target_genes = None

        if isinstance(required_genes, dict):
            genes = required_genes.get(fragment_id)

            if isinstance(genes, (list, tuple)) and genes:
                target_genes = genes

        if target_genes is None:

            print(
                "GEOTHERMAL SAMPLE ROUTE:",
                fragment_id,
                "-> BIO EXCHANGE (NO GENE REQUIREMENT)"
            )

            return transfer_output(
                lab,
                exchange,
                fragment_id,
                output_stacks
            )

        if dna_sequencer is None:
            return "dna_sequencer_unavailable"

        print(
            "GEOTHERMAL SAMPLE ROUTE:",
            fragment_id,
            "-> DNA SEQUENCER",
            "TARGET GENES:",
            target_genes
        )

        return transfer_output(
            lab,
            dna_sequencer,
            fragment_id,
            output_stacks
        )

    if biome == "volcanic":

        return route_volcanic_sample(
            lab,
            exchange,
            caster,
            fragment_id,
            comms,
            poll_interval,
            result_timeout,
            output_stacks
        )

    order = exchange.active_order()

    if order is None:
        return "no_active_order"

    target_glow = getattr(
        order,
        "target_glow",
        None
    )

    if target_glow is not None:

        if luminizer is None:
            return "luminizer_unavailable"

        return transfer_output(
            lab,
            luminizer,
            fragment_id,
            output_stacks
        )

    return transfer_output(
        lab,
        exchange,
        fragment_id,
        output_stacks
    )


# ==========================================
# PENDING OUTPUT ROUTING
# ==========================================

def route_pending_output(
    lab,
    exchange,
    luminizer,
    conditioner,
    dna_sequencer,
    caster=None,
    comms=None,
    poll_interval=5,
    result_timeout=120
):

    try:
        stacks = lab.output.stacks()

    except Exception:
        return "output_read_error"

    deferred_status = None

    for stack in stacks:

        if stack.count <= 0:
            continue

        status = route_extracted_sample(
            lab,
            exchange,
            luminizer,
            conditioner,
            dna_sequencer,
            stack.id,
            caster,
            stacks,
            comms,
            poll_interval,
            result_timeout
        )

        if status == "ok":
            return "ok"

        if status in (
            "caster_busy",
            "caster_input_pending",
            "caster_not_required",
            "fragment_not_required",
        ):
            deferred_status = status
            continue

        if status == "no_matching_output":
            continue

        if deferred_status is None:
            deferred_status = status

    if deferred_status in (
        "caster_busy",
        "caster_input_pending",
        "caster_not_required",
        "fragment_not_required",
    ):
        return "no_pending_output"

    return deferred_status or "no_pending_output"


# ==========================================
# BIO CASTER RECIPE REQUEST
# ==========================================

def request_caster_recipe(
    lab,
    caster,
    fragment_id,
    comms,
    poll_interval,
    result_timeout
):

    command_channel = (
        "bio.caster.command."
        + lab.outpost.id
        + "."
        + caster.id
    )

    result_channel = (
        "bio.caster.result."
        + lab.outpost.id
        + "."
        + lab.id
    )

    request_id = (
        lab.id
        + "-"
        + caster.id
        + "-"
        + fragment_id
    )

    payload = {
        "request_id": request_id,
        "recipe_id": fragment_id,
        "reply_channel": result_channel,
    }

    sent = comms.send(
        command_channel,
        payload
    )

    if get_value(sent, "status") != "ok":

        print(
            "CASTER RECIPE REQUEST SEND FAILED:",
            get_value(sent, "message", "")
        )

        return "send_failed"

    elapsed = 0

    while elapsed <= result_timeout:

        received = comms.receive(
            result_channel
        )

        if received is not None:

            packet = get_value(
                received,
                "packet"
            )

            if packet is not None:

                response = get_value(
                    packet,
                    "value"
                )

                if isinstance(response, dict):

                    if (
                        response.get("request_id") == request_id
                        and response.get("caster_id") == caster.id
                    ):

                        status = response.get("status")

                        if (
                            status == "ok"
                            and caster.recipe() == fragment_id
                        ):
                            return "ok"

                        return status or "invalid_response"

        sleep(poll_interval)
        elapsed += poll_interval

    print(
        "CASTER RECIPE REQUEST TIMEOUT:",
        fragment_id
    )

    return "timeout"


# ==========================================
# BIO CASTER MATERIAL REQUEST
# ==========================================

def request_caster_materials(
    lab,
    exchange,
    caster,
    order,
    recipe_id,
    comms,
    request_state,
    request_sequence
):

    order_id = get_value(
        order,
        "id",
        recipe_id
    )

    state_key = str(order_id) + ":" + recipe_id
    current_state = request_state.get(state_key)

    if current_state is not None:

        if current_state.get("pending"):
            return "in_flight", request_sequence

        cooldown = current_state.get("cooldown", 0)

        if cooldown > 0:

            current_state["cooldown"] = cooldown - 1
            return "cooldown", request_sequence

        del request_state[state_key]

    try:

        current_recipe = caster.recipe()

        if current_recipe != recipe_id:

            print(
                "CASTER MATERIAL PLAN SKIPPED:",
                "REQUESTED RECIPE:",
                recipe_id,
                "CURRENT RECIPE:",
                current_recipe
            )

            return "recipe_mismatch", request_sequence

        required = caster.required_materials()

    except Exception as error:

        print(
            "CASTER MATERIAL QUERY FAILED:",
            str(error)
        )

        return "materials_query_failed", request_sequence

    if not isinstance(required, dict):
        return "invalid_required_materials", request_sequence

    per_cast = {}

    for item_id, quantity in required.items():

        if (
            not isinstance(item_id, str)
            or not item_id
            or not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity < 0
        ):

            print(
                "INVALID CASTER MATERIAL:",
                item_id,
                quantity
            )

            return "invalid_material", request_sequence

        if quantity > 0:
            per_cast[item_id] = quantity

    if not per_cast:

        print(
            "CASTER RECIPE HAS NO MATERIAL REQUIREMENTS:",
            recipe_id
        )

        return "no_materials", request_sequence

    remaining_outputs = get_remaining_requirements(
        order
    ).get(recipe_id, 0)

    try:

        caster_output_pending = get_stack_count(
            caster.output.stacks(),
            recipe_id
        )

        lab_output_pending = get_stack_count(
            lab.output.stacks(),
            recipe_id
        )

    except Exception as error:

        print(
            "CASTER OUTPUT INVENTORY READ FAILED:",
            str(error)
        )

        return "output_state_unavailable", request_sequence

    # BioOrder.in_transit already includes Exchange Input.
    # Lab Output and Caster Output are separate pending inventories.
    casts_needed = max(
        0,
        remaining_outputs
        - caster_output_pending
        - lab_output_pending
    )

    if casts_needed <= 0:

        print(
            "CASTER MATERIAL PLAN:",
            recipe_id,
            "REMAINING:",
            remaining_outputs,
            "CASTER OUTPUT:",
            caster_output_pending,
            "LAB OUTPUT:",
            lab_output_pending,
            "CASTS NEEDED:",
            casts_needed
        )

        return "no_casts_needed", request_sequence

    total_required = {
        item_id: quantity * casts_needed
        for item_id, quantity in per_cast.items()
    }

    # Only transfer one cast's materials at a time.
    # The full remaining requirement is still used for supply planning.
    transfer_failures = transfer_caster_materials_to_input(
        lab,
        caster,
        per_cast
    )

    if transfer_failures is None:
        return "material_inventory_unavailable", request_sequence

    available = get_caster_material_inventory(
        lab,
        caster,
        total_required.keys()
    )

    if available is None:
        return "material_inventory_unavailable", request_sequence

    pending_materials = {}

    for pending_state in request_state.values():

        if pending_state.get("pending"):

            for item_id, quantity in pending_state.get(
                "materials",
                {}
            ).items():

                pending_materials[item_id] = (
                    pending_materials.get(item_id, 0)
                    + quantity
                )

    materials = {}

    for item_id, quantity in total_required.items():

        already_available = (
            available.get(item_id, 0)
            + pending_materials.get(item_id, 0)
        )

        deficit = max(
            0,
            quantity - already_available
        )

        if deficit > 0:
            materials[item_id] = deficit

    print(
        "CASTER MATERIAL PLAN:",
        "RECIPE:",
        recipe_id,
        "ORDER REMAINING:",
        remaining_outputs,
        "CASTER OUTPUT:",
        caster_output_pending,
        "LAB OUTPUT:",
        lab_output_pending,
        "CASTS NEEDED:",
        casts_needed,
        "PER CAST:",
        per_cast,
        "TOTAL:",
        total_required,
        "AVAILABLE:",
        available,
        "IN FLIGHT:",
        pending_materials,
        "TRANSFER FAILED:",
        transfer_failures,
        "DEFICIT:",
        materials
    )

    if not materials:

        if transfer_failures:

            return "material_transfer_pending", request_sequence

        return "materials_satisfied", request_sequence

    request_sequence += 1

    request_id = (
        lab.id
        + "-"
        + caster.id
        + "-"
        + str(order_id)
        + "-"
        + recipe_id
        + "-"
        + str(request_sequence)
    )

    payload = {
        "type": "material_supply_request",
        "request_id": request_id,
        "lab_id": lab.id,
        "caster_id": caster.id,
        "destination_outpost_id": lab.outpost.id,
        "recipe_id": recipe_id,
        "materials": materials,
        "reply_channel": (
            "bio.caster.material.result."
            + lab.id
        ),
    }

    sent = comms.send(
        "bio.caster.material.request",
        payload
    )

    if get_value(sent, "status") != "ok":

        print(
            "CASTER MATERIAL REQUEST FAILED:",
            get_value(sent, "message", "")
        )

        return "send_failed", request_sequence

    request_state[state_key] = {
        "request_id": request_id,
        "materials": materials,
        "recipe_id": recipe_id,
        "pending": True,
        "cooldown": 0,
    }

    print(
        "CASTER MATERIAL REQUEST SENT:",
        request_id,
        materials
    )

    return "sent", request_sequence


def receive_caster_material_results(
    lab,
    caster,
    comms,
    request_state
):

    result_channel = (
        "bio.caster.material.result."
        + lab.id
    )

    while True:

        received = comms.receive(
            result_channel
        )

        if received is None:
            return

        # Empty Signal Bus responses must return to the main loop.
        if get_value(received, "status") == "empty":
            return

        packet = get_value(
            received,
            "packet"
        )

        if packet is None:
            return

        response = get_value(
            packet,
            "value"
        )

        if not isinstance(response, dict):
            continue

        if (
            response.get("type") != "material_supply_result"
            or response.get("caster_id") != caster.id
        ):
            continue

        request_id = response.get("request_id")
        matched_key = None

        for state_key, state in request_state.items():

            if state.get("request_id") == request_id:
                matched_key = state_key
                break

        if matched_key is None:
            continue

        delivered = response.get("delivered")

        if not isinstance(delivered, dict):
            delivered = {}

        delivered_total = 0

        for quantity in delivered.values():

            if (
                isinstance(quantity, int)
                and not isinstance(quantity, bool)
                and quantity > 0
            ):
                delivered_total += quantity

        status = response.get(
            "status",
            "unknown"
        )

        state = request_state[matched_key]
        state["pending"] = False
        state["status"] = status
        state["delivered"] = delivered

        state["cooldown"] = (
            1 if delivered_total > 0 else 12
        )

        print(
            "CASTER MATERIAL RESULT:",
            request_id,
            status,
            delivered
        )