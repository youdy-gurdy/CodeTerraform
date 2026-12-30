# ==========================================
# BIO LAB
# BIOME-INDEPENDENT BIO EXCHANGE PROCESSING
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


def get_collection_order_state(exchange, fragment_id, caster=None):

    order = exchange.active_order()

    if order is None:
        return {
            "order_id": None,
            "requested_fragment": fragment_id,
            "active_order": None,
        }

    remaining = get_remaining_requirements(order)

    recipe_id = None

    if caster is not None:
        try:
            recipe_id = caster.recipe()
        except Exception:
            pass

    tracked_ids = [fragment_id]

    if recipe_id and recipe_id not in tracked_ids:
        tracked_ids.append(recipe_id)

    def get_values(source, item_ids):
        if not isinstance(source, dict):
            return {}

        return {
            item_id: source.get(item_id, 0)
            for item_id in item_ids
        }

    state = {
        "order_id": get_value(order, "id"),
        "requested_fragment": fragment_id,
        "caster_recipe": recipe_id,
        "requires": get_values(
            get_value(order, "requires", {}),
            tracked_ids
        ),
        "delivered": get_values(
            get_value(order, "delivered", {}),
            tracked_ids
        ),
        "in_transit": get_values(
            get_value(order, "in_transit", {}),
            tracked_ids
        ),
        "remaining": get_values(
            remaining,
            tracked_ids
        ),
    }

    if caster is not None and recipe_id is not None:

        try:
            state["caster_output"] = get_stack_count(
                caster.output.stacks(),
                recipe_id
            )
        except Exception:
            state["caster_output"] = "unavailable"

        try:
            state["exchange_input"] = get_exchange_input_count(
                exchange,
                recipe_id
            )
        except Exception:
            state["exchange_input"] = "unavailable"

    return state


def log_collection_order_state(
    label,
    exchange,
    fragment_id,
    caster=None
):

    try:
        state = get_collection_order_state(
            exchange,
            fragment_id,
            caster
        )

        print(
            "COLLECTION ORDER DIAGNOSTIC:",
            label,
            state
        )

    except Exception as error:

        print(
            "COLLECTION ORDER DIAGNOSTIC FAILED:",
            label,
            str(error)
        )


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

        return False

    if not isinstance(chamber_materials, dict):
        return False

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
            return False

        needed = max(
            0,
            required_quantity - buffered - loaded
        )

        if needed <= 0:
            continue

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
                    "WAREHOUSE:",
                    warehouse.id,
                    "STATUS:",
                    result.get("status"),
                    "MOVED:",
                    result.get("moved"),
                    "MESSAGE:",
                    result.get("message")
                )

    return True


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
# SPECIMEN HANDOFF
# ==========================================

def receive_specimen(lab, collector, poll_interval):

    if lab.specimen is not None:
        return "lab_occupied"

    while True:

        result = lab.take_from(collector)

        if result.status == "ok":

            print(
                "SPECIMEN RECEIVED:",
                collector.id
            )

            return "received"

        if result.status in (
            "busy",
            "source_busy",
        ):

            sleep(poll_interval)
            continue

        if result.status == "source_empty":
            return "source_empty"

        print(
            "SPECIMEN HANDOFF FAILED:",
            result.status,
            result.message
        )

        return result.status


# ==========================================
# SIGNAL BUS REQUEST
# ==========================================

def next_request_id(lab, collector, sequence):

    sequence += 1

    request_id = (
        lab.id
        + "-"
        + collector.id
        + "-"
        + str(sequence)
    )

    return request_id, sequence


def request_collection(
    lab,
    collector,
    exchange,
    caster,
    fragment_id,
    comms,
    poll_interval,
    result_timeout,
    sequence
):

    request_id, sequence = next_request_id(
        lab,
        collector,
        sequence
    )

    command_channel = (
        "bio.recipe.command."
        + lab.outpost.id
        + "."
        + collector.id
    )

    result_channel = (
        "bio.recipe.result."
        + lab.outpost.id
        + "."
        + lab.id
    )

    payload = {
        "request_id": request_id,
        "fragment_id": fragment_id,
        "reply_channel": result_channel,
    }

    print("------------------------------------------")
    print("REQUESTING FRAGMENT:", fragment_id)
    print("REQUEST ID:", request_id)

    log_collection_order_state(
        "BEFORE REQUEST",
        exchange,
        fragment_id,
        caster
    )

    sent = comms.send(
        command_channel,
        payload
    )

    if get_value(sent, "status") != "ok":

        print(
            "COLLECTION REQUEST SEND FAILED:",
            get_value(sent, "message", "")
        )

        return "send_failed", sequence

    elapsed = 0

    while elapsed <= result_timeout:

        received = comms.receive(result_channel)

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
                        and response.get("collector_id") == collector.id
                    ):

                        status = response.get("status")

                        print(
                            "COLLECTION RESULT:",
                            status
                        )

                        log_collection_order_state(
                            "AFTER RESULT",
                            exchange,
                            fragment_id,
                            caster
                        )

                        return status, sequence

        if (
            lab.specimen is None
            and collector.cargo is not None
        ):

            print(
                "COLLECTOR CARGO DETECTED AFTER REQUEST"
            )

            log_collection_order_state(
                "AFTER CARGO DETECTED",
                exchange,
                fragment_id,
                caster
            )

            return "collected", sequence

        sleep(poll_interval)
        elapsed += poll_interval

    if (
        lab.specimen is None
        and collector.cargo is not None
    ):

        log_collection_order_state(
            "AFTER CARGO DETECTED",
            exchange,
            fragment_id,
            caster
        )

        return "collected", sequence

    print(
        "COLLECTION REQUEST TIMEOUT:",
        fragment_id
    )

    log_collection_order_state(
        "AFTER TIMEOUT",
        exchange,
        fragment_id,
        caster
    )

    return "timeout", sequence


# ==========================================
# PENDING SAMPLE COUNT
# ==========================================

def get_pending_count(
    lab,
    fragment_id,
    luminizer,
    conditioner,
    dna_sequencer,
    caster=None
):

    total = 0

    specimen = lab.specimen

    if (
        specimen is not None
        and specimen.fragment_id == fragment_id
    ):
        total += 1

    try:

        total += get_stack_count(
            lab.output.stacks(),
            fragment_id
        )

    except Exception:
        pass

    if luminizer is not None:

        try:

            total += get_stack_count(
                luminizer.input.stacks(),
                fragment_id
            )

        except Exception:
            pass

        try:

            chamber = luminizer.chamber

            if (
                chamber is not None
                and chamber.fragment_id == fragment_id
            ):
                total += 1

        except Exception:
            pass

        try:

            total += get_stack_count(
                luminizer.output.stacks(),
                fragment_id
            )

        except Exception:
            pass

    if conditioner is not None:

        try:

            total += get_stack_count(
                conditioner.input.stacks(),
                fragment_id
            )

        except Exception:
            pass

        try:

            chamber_fragment = conditioner.fragment()

            if chamber_fragment == fragment_id:
                total += 1

        except Exception:
            pass

        try:

            total += get_stack_count(
                conditioner.output.stacks(),
                fragment_id
            )

        except Exception:
            pass

    if dna_sequencer is not None:

        try:

            total += get_stack_count(
                dna_sequencer.input.stacks(),
                fragment_id
            )

        except Exception:
            pass

        try:

            chamber = dna_sequencer.chamber

            if (
                chamber is not None
                and chamber.fragment_id == fragment_id
            ):
                total += 1

        except Exception:
            pass

        try:

            total += get_stack_count(
                dna_sequencer.output.stacks(),
                fragment_id
            )

        except Exception:
            pass

    if caster is not None:

        try:

            total += get_stack_count(
                caster.input.stacks(),
                fragment_id
            )

        except Exception:
            pass

        try:

            if caster.fragment() == fragment_id:
                total += 1

        except Exception:
            pass

    return total


# ==========================================
# SAMPLE ROUTING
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


def route_extracted_sample(
    lab,
    exchange,
    luminizer,
    conditioner,
    dna_sequencer,
    fragment_id,
    caster=None,
    output_stacks=None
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

        if caster is None:
            return "caster_unavailable"

        try:
            required_fragment = caster.required_fragment()
            chamber_fragment = caster.fragment()
            input_stacks = caster.input.stacks()

        except Exception:
            return "caster_state_unavailable"

        if required_fragment != fragment_id:
            return "caster_not_required"

        if chamber_fragment is not None:
            return "caster_busy"

        if get_stack_count(
            input_stacks,
            fragment_id
        ) > 0:
            return "caster_input_pending"

        return transfer_output(
            lab,
            caster,
            fragment_id,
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
    volcanic_order = None
    volcanic_required = {}

    if lab.outpost.biome == "volcanic" and caster is not None:
        try:
            volcanic_order = exchange.active_order()

            if volcanic_order is not None:
                volcanic_required = get_remaining_requirements(
                    volcanic_order
                )

        except Exception:
            volcanic_order = None
            volcanic_required = {}

    for stack in stacks:

        if stack.count <= 0:
            continue

        if (
            lab.outpost.biome == "volcanic"
            and caster is not None
            and volcanic_order is not None
        ):

            target_recipe = None

            for recipe_id, remaining in volcanic_required.items():

                if remaining <= 0:
                    continue

                try:
                    recipe = caster.find_recipe(recipe_id)
                except Exception:
                    recipe = None

                if (
                    recipe is not None
                    and recipe.fragment_id == stack.id
                ):
                    target_recipe = recipe_id
                    break

            if target_recipe is None:
                try:
                    current_recipe = caster.recipe()
                    current_raw = caster.required_fragment()
                except Exception:
                    current_recipe = None
                    current_raw = None

                if (
                    current_recipe in volcanic_required
                    and volcanic_required.get(current_recipe, 0) > 0
                    and current_raw == stack.id
                ):
                    target_recipe = current_recipe

            if target_recipe is not None:

                try:
                    chamber_fragment = caster.fragment()
                    current_recipe = caster.recipe()
                    current_raw = caster.required_fragment()
                    input_stacks = caster.input.stacks()
                except Exception:
                    deferred_status = "caster_state_unavailable"
                    continue

                current_raw_pending = (
                    current_raw is not None
                    and get_stack_count(
                        input_stacks,
                        current_raw
                    ) > 0
                )

                if chamber_fragment is not None:
                    deferred_status = "caster_busy"
                    continue

                if (
                    current_recipe != target_recipe
                    and current_raw_pending
                ):
                    deferred_status = "caster_input_pending"
                    continue

                if current_recipe != target_recipe:

                    if comms is None:
                        deferred_status = "caster_recipe_unavailable"
                        continue

                    recipe_status = request_caster_recipe(
                        lab,
                        caster,
                        target_recipe,
                        comms,
                        poll_interval,
                        result_timeout
                    )

                    if recipe_status != "ok":
                        deferred_status = "caster_recipe_" + str(recipe_status)
                        continue

                try:
                    required_fragment = caster.required_fragment()
                    input_stacks = caster.input.stacks()
                except Exception:
                    deferred_status = "caster_state_unavailable"
                    continue

                if required_fragment != stack.id:
                    deferred_status = "caster_not_required"
                    continue

                if get_stack_count(input_stacks, stack.id) > 0:
                    deferred_status = "caster_input_pending"
                    continue

                status = transfer_output(
                    lab,
                    caster,
                    stack.id,
                    stacks
                )

            else:
                status = route_extracted_sample(
                    lab,
                    exchange,
                    luminizer,
                    conditioner,
                    dna_sequencer,
                    stack.id,
                    caster,
                    stacks
                )

        else:
            status = route_extracted_sample(
                lab,
                exchange,
                luminizer,
                conditioner,
                dna_sequencer,
                stack.id,
                caster,
                stacks
            )

        if status == "ok":
            return "ok"

        if status in (
            "caster_busy",
            "caster_input_pending",
            "caster_not_required",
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
    ):
        return "no_pending_output"

    return deferred_status or "no_pending_output"


# ==========================================
# SPECIMEN PROCESSING
# ==========================================

def process_specimen(
    lab,
    exchange,
    luminizer,
    conditioner,
    dna_sequencer,
    caster=None
):

    specimen = lab.specimen

    if specimen is None:
        return "waiting_for_specimen"

    fragment_id = specimen.fragment_id

    if specimen.stage == "collected":

        result = lab.analyze()

        print(
            "ANALYZE RESULT:",
            result.status
        )

        if result.status != "ok":
            return result.status

    specimen = lab.specimen

    if specimen is None:
        return "specimen_missing_after_analysis"

    if specimen.stage != "analyzed":
        return "invalid_specimen_stage"

    order = exchange.active_order()

    if order is None:
        return "no_active_order"

    remaining = get_remaining_requirements(order)

    is_required = fragment_id in remaining

    if (
        not is_required
        and lab.outpost.biome == "volcanic"
        and caster is not None
    ):

        is_required = (
            caster.recipe() in remaining
            and caster.required_fragment() == fragment_id
        )

    if not is_required:
        return "fragment_not_required"

    recipe = specimen.recipe

    if not isinstance(recipe, dict):
        return "invalid_recipe"

    loaded = lab.loaded_reagents or {}

    for reagent_id, required_quantity in recipe.items():

        loaded_quantity = loaded.get(
            reagent_id,
            0
        )

        needed = required_quantity - loaded_quantity

        if needed <= 0:
            continue

        if not transfer_reagent_to_lab(
            lab,
            reagent_id,
            needed
        ):
            return "reagent_unavailable"

        result = lab.load(
            reagent_id,
            needed
        )

        print(
            "REAGENT LOAD:",
            reagent_id,
            needed,
            result.status
        )

        if result.status != "ok":
            return result.status

        loaded = lab.loaded_reagents or {}

    for reagent_id, required_quantity in recipe.items():

        if loaded.get(reagent_id, 0) < required_quantity:
            return "reagents_incomplete"

    result = lab.extract()

    print(
        "EXTRACT RESULT:",
        result.status
    )

    if result.status != "ok":
        return result.status

    return route_extracted_sample(
        lab,
        exchange,
        luminizer,
        conditioner,
        dna_sequencer,
        fragment_id,
        caster
    )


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

        output_pending = get_stack_count(
            caster.output.stacks(),
            recipe_id
        )

        exchange_input_pending = get_exchange_input_count(
            exchange,
            recipe_id
        )

    except Exception as error:

        print(
            "CASTER OUTPUT INVENTORY READ FAILED:",
            str(error)
        )

        return "output_state_unavailable", request_sequence

    casts_needed = max(
        0,
        remaining_outputs
        - output_pending
        - exchange_input_pending
    )

    if casts_needed <= 0:

        print(
            "CASTER MATERIAL PLAN:",
            recipe_id,
            "REMAINING:",
            remaining_outputs,
            "OUTPUT PENDING:",
            output_pending,
            "EXCHANGE INPUT:",
            exchange_input_pending,
            "CASTS NEEDED:",
            casts_needed
        )

        return "no_casts_needed", request_sequence

    total_required = {
        item_id: quantity * casts_needed
        for item_id, quantity in per_cast.items()
    }

    transfer_status = transfer_caster_materials_to_input(
        lab,
        caster,
        total_required
    )

    if not transfer_status:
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
        output_pending,
        "EXCHANGE INPUT:",
        exchange_input_pending,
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
        "DEFICIT:",
        materials
    )

    if not materials:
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


# ==========================================
# TARGET SELECTION
# ==========================================

def select_fragment_to_collect(
    lab,
    exchange,
    luminizer,
    conditioner,
    dna_sequencer,
    caster=None,
    comms=None,
    poll_interval=5,
    result_timeout=120,
    material_request_state=None,
    material_request_sequence=0
):

    if material_request_state is None:
        material_request_state = {}

    order = exchange.active_order()

    if order is None:
        return None, material_request_sequence

    required = get_remaining_requirements(order)

    if not required:
        return None, material_request_sequence

    for fragment_id, remaining in required.items():

        cast_recipe = None

        if lab.outpost.biome == "volcanic" and caster is not None:
            cast_recipe = caster.find_recipe(fragment_id)

        if cast_recipe is not None:

            chamber_fragment = caster.fragment()
            current_raw = caster.required_fragment()

            try:
                input_stacks = caster.input.stacks()
            except Exception:
                input_stacks = []

            current_raw_pending = (
                current_raw is not None
                and get_stack_count(input_stacks, current_raw) > 0
            )

            if (
                caster.recipe() != fragment_id
                and (chamber_fragment is not None or current_raw_pending)
            ):
                continue

            if caster.recipe() != fragment_id:

                if comms is None:
                    continue

                status = request_caster_recipe(
                    lab,
                    caster,
                    fragment_id,
                    comms,
                    poll_interval,
                    result_timeout
                )

                print(
                    "BIO LAB CASTER RECIPE REQUEST:",
                    fragment_id,
                    status
                )

                if status != "ok":
                    continue

            if caster.recipe() != fragment_id:
                continue

            if comms is not None:

                material_status, material_request_sequence = request_caster_materials(
                    lab,
                    exchange,
                    caster,
                    order,
                    fragment_id,
                    comms,
                    material_request_state,
                    material_request_sequence
                )

                if material_status not in (
                    "sent",
                    "in_flight",
                    "cooldown",
                    "no_materials",
                    "no_casts_needed",
                    "materials_satisfied",
                ):

                    print(
                        "BIO CASTER MATERIAL REQUEST STATUS:",
                        material_status
                    )

            raw_fragment_id = caster.required_fragment()

            if not isinstance(raw_fragment_id, str):
                continue

            pending = get_pending_count(
                lab,
                raw_fragment_id,
                luminizer,
                conditioner,
                dna_sequencer,
                caster
            )

            try:
                pending += get_stack_count(
                    caster.output.stacks(),
                    fragment_id
                )

                pending += get_exchange_input_count(
                    exchange,
                    fragment_id
                )

            except Exception as error:
                print(
                    "BIO EXCHANGE INPUT READ FAILED:",
                    str(error)
                )
                continue

            needed = remaining - pending

            print(
                "CAST PLAN:",
                "TARGET:", fragment_id,
                "RAW:", raw_fragment_id,
                "ORDER REMAINING:", remaining,
                "PENDING:", pending,
                "NEEDED:", needed
            )

            if needed > 0:
                return raw_fragment_id, material_request_sequence

            continue

        pending = get_pending_count(
            lab,
            fragment_id,
            luminizer,
            conditioner,
            dna_sequencer,
            caster
        )

        needed = remaining - pending

        print(
            "FRAGMENT PLAN:",
            fragment_id,
            "ORDER REMAINING:", remaining,
            "PENDING:", pending,
            "NEEDED:", needed
        )

        if needed > 0:
            return fragment_id, material_request_sequence

    return None, material_request_sequence


# ==========================================
# MAIN
# ==========================================

def run(
    lab,
    poll_interval=5,
    result_timeout=120
):

    print("=== BIO LAB v1.7 ===")
    print("BIO LAB:", lab.id)
    print("OUTPOST:", lab.outpost.id)
    print("BIOME:", lab.outpost.biome)

    comms = get_component("comms")

    if comms is None:

        lab.set_status(
            "Signal Bus unavailable",
            "error"
        )

        return

    collector = resolve_one(
        lab,
        "bio_collector",
        "BIO COLLECTOR"
    )

    exchange = resolve_one(
        lab,
        "bio_exchange",
        "BIO EXCHANGE"
    )

    luminizer = None
    conditioner = None
    dna_sequencer = None
    caster = None

    biome = lab.outpost.biome

    if biome == "deep":

        conditioner = resolve_one(
            lab,
            "bio_conditioner",
            "BIO CONDITIONER"
        )

    elif biome == "geothermal":

        dna_sequencer = resolve_one(
            lab,
            "dna_sequencer",
            "DNA SEQUENCER"
        )

    elif biome == "volcanic":

        caster = resolve_one(
            lab,
            "bio_caster",
            "BIO CASTER"
        )

    else:

        luminizer = resolve_one(
            lab,
            "bio_luminizer",
            "BIO LUMINIZER"
        )

    if collector is None or exchange is None:

        lab.set_status(
            "Required component unavailable",
            "error"
        )

        return

    if (
        collector.outpost.id != lab.outpost.id
        or exchange.outpost.id != lab.outpost.id
    ):

        lab.set_status(
            "Component outpost mismatch",
            "error"
        )

        return

    if biome == "deep":

        if conditioner is None:

            lab.set_status(
                "Bio Conditioner unavailable",
                "error"
            )

            return

        if conditioner.outpost.id != lab.outpost.id:

            lab.set_status(
                "Bio Conditioner outpost mismatch",
                "error"
            )

            return

    elif biome == "geothermal":

        if (
            dna_sequencer is not None
            and dna_sequencer.outpost.id != lab.outpost.id
        ):

            lab.set_status(
                "DNA Sequencer outpost mismatch",
                "error"
            )

            return

    elif biome == "volcanic":

        if caster is None:

            lab.set_status(
                "Bio Caster unavailable",
                "error"
            )

            return

        if caster.outpost.id != lab.outpost.id:

            lab.set_status(
                "Bio Caster outpost mismatch",
                "error"
            )

            return

    elif luminizer is not None:

        if luminizer.outpost.id != lab.outpost.id:

            print("LUMINIZER OUTPOST MISMATCH")
            luminizer = None

    print("COLLECTOR:", collector.id)
    print("EXCHANGE:", exchange.id)

    if luminizer is not None:
        print("LUMINIZER:", luminizer.id)

    if conditioner is not None:
        print("BIO CONDITIONER:", conditioner.id)

    if dna_sequencer is not None:
        print("DNA SEQUENCER:", dna_sequencer.id)

    if caster is not None:
        print("BIO CASTER:", caster.id)

    sequence = 0
    material_request_state = {}
    material_request_sequence = 0

    while True:

        if caster is not None:
            receive_caster_material_results(
                lab,
                caster,
                comms,
                material_request_state
            )

        output_status = route_pending_output(
            lab,
            exchange,
            luminizer,
            conditioner,
            dna_sequencer,
            caster,
            comms,
            poll_interval,
            result_timeout
        )

        if output_status not in (
            "no_pending_output",
            "ok",
            "no_matching_output",
        ):

            print(
                "PENDING OUTPUT ROUTE:",
                output_status
            )

            sleep(poll_interval)
            continue

        if lab.specimen is not None:

            status = process_specimen(
                lab,
                exchange,
                luminizer,
                conditioner,
                dna_sequencer,
                caster
            )

            print(
                "BIO LAB PROCESS:",
                status
            )

            if lab.specimen is not None:

                lab.set_status(
                    "Processing specimen: "
                    + str(lab.specimen.fragment_id)
                )

                sleep(poll_interval)
                continue

            if status not in (
                "ok",
                "no_matching_output",
                "caster_busy",
                "caster_input_pending",
            ):

                print(
                    "BIO LAB WAIT:",
                    status
                )

                sleep(poll_interval)
                continue

            continue

        if collector.cargo is not None:

            status = receive_specimen(
                lab,
                collector,
                poll_interval
            )

            if status != "received":

                print(
                    "CARGO RECOVERY FAILED:",
                    status
                )

                sleep(poll_interval)
                continue

            continue

        fragment_id, material_request_sequence = select_fragment_to_collect(
            lab,
            exchange,
            luminizer,
            conditioner,
            dna_sequencer,
            caster,
            comms,
            poll_interval,
            result_timeout,
            material_request_state,
            material_request_sequence
        )

        if fragment_id is None:

            lab.set_status(
                "Waiting for required samples or order"
            )

            sleep(poll_interval)
            continue

        status, sequence = request_collection(
            lab,
            collector,
            exchange,
            caster,
            fragment_id,
            comms,
            poll_interval,
            result_timeout,
            sequence
        )

        if status == "not_found":

            print(
                "FRAGMENT NOT FOUND:",
                fragment_id
            )

            sleep(poll_interval)
            continue

        if status != "collected":

            print(
                "COLLECTION REQUEST FAILED:",
                status
            )

            sleep(poll_interval)
            continue

        status = receive_specimen(
            lab,
            collector,
            poll_interval
        )

        if status != "received":

            print(
                "SPECIMEN RECEIVE FAILED:",
                status
            )

            sleep(poll_interval)
            continue