# ==========================================
# BIO LAB COLLECTION
# SPECIMEN COLLECTION AND PENDING COUNTS
# ==========================================

from bio_exchange.orders import get_remaining_requirements
from bio_exchange.lab.routing import (
    get_value,
    get_stack_count,
    get_exchange_input_count,
    request_caster_recipe,
    request_caster_materials,
)


# ==========================================
# COLLECTION ORDER DIAGNOSTICS
# ==========================================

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
# SIGNAL BUS COLLECTION REQUEST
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
    caster=None,
    lab_output_fragment_id=None
):
    """
    Returns:
        int  : inventory count was read successfully
        None : at least one required inventory read failed

    fragment_id:
        Fragment ID used for specimen and processing inventories.

    lab_output_fragment_id:
        Fragment ID used specifically for Lab Output.
        This can differ from fragment_id during Caster processing.

    A failed inventory read must never be treated as zero.
    """

    total = 0

    specimen = lab.specimen

    if (
        specimen is not None
        and specimen.fragment_id == fragment_id
    ):
        total += 1

    output_fragment_id = (
        lab_output_fragment_id
        if lab_output_fragment_id is not None
        else fragment_id
    )

    try:

        total += get_stack_count(
            lab.output.stacks(),
            output_fragment_id
        )

    except Exception as error:

        print(
            "LAB OUTPUT INVENTORY READ FAILED:",
            str(error)
        )

        return None

    if luminizer is not None:

        try:

            total += get_stack_count(
                luminizer.input.stacks(),
                fragment_id
            )

            chamber = luminizer.chamber

            if (
                chamber is not None
                and chamber.fragment_id == fragment_id
            ):
                total += 1

            total += get_stack_count(
                luminizer.output.stacks(),
                fragment_id
            )

        except Exception as error:

            print(
                "LUMINIZER INVENTORY READ FAILED:",
                str(error)
            )

            return None

    if conditioner is not None:

        try:

            total += get_stack_count(
                conditioner.input.stacks(),
                fragment_id
            )

            chamber_fragment = conditioner.fragment()

            if chamber_fragment == fragment_id:
                total += 1

            total += get_stack_count(
                conditioner.output.stacks(),
                fragment_id
            )

        except Exception as error:

            print(
                "CONDITIONER INVENTORY READ FAILED:",
                str(error)
            )

            return None

    if dna_sequencer is not None:

        try:

            total += get_stack_count(
                dna_sequencer.input.stacks(),
                fragment_id
            )

            chamber = dna_sequencer.chamber

            if (
                chamber is not None
                and chamber.fragment_id == fragment_id
            ):
                total += 1

            total += get_stack_count(
                dna_sequencer.output.stacks(),
                fragment_id
            )

        except Exception as error:

            print(
                "DNA SEQUENCER INVENTORY READ FAILED:",
                str(error)
            )

            return None

    if caster is not None:

        try:

            total += get_stack_count(
                caster.input.stacks(),
                fragment_id
            )

            if caster.fragment() == fragment_id:
                total += 1

        except Exception as error:

            print(
                "CASTER INVENTORY READ FAILED:",
                str(error)
            )

            return None

    return total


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

        if lab.outpost.biome == "volcanic":

            if caster is None:
                print("CASTER UNAVAILABLE: COLLECTION PAUSED")
                return None, material_request_sequence

            try:
                cast_recipe = caster.find_recipe(fragment_id)

            except Exception as error:

                print(
                    "CASTER RECIPE LOOKUP FAILED:",
                    fragment_id,
                    str(error)
                )

                # Unknown recipe state must not be treated as
                # a direct-to-Exchange material.
                return None, material_request_sequence

        if cast_recipe is not None:

            try:

                chamber_fragment = caster.fragment()
                current_raw = caster.required_fragment()
                input_stacks = caster.input.stacks()
                current_recipe = caster.recipe()

            except Exception as error:

                print(
                    "CASTER STATE READ FAILED:",
                    str(error)
                )

                return None, material_request_sequence

            current_raw_pending = (
                current_raw is not None
                and get_stack_count(
                    input_stacks,
                    current_raw
                ) > 0
            )

            if (
                current_recipe != fragment_id
                and (
                    chamber_fragment is not None
                    or current_raw_pending
                    or any(
                        stack.count > 0
                        for stack in input_stacks
                    )
                )
            ):
                continue

            if current_recipe != fragment_id:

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

            try:

                if caster.recipe() != fragment_id:
                    continue

                raw_fragment_id = caster.required_fragment()

            except Exception as error:

                print(
                    "CASTER RECIPE STATE FAILED:",
                    str(error)
                )

                return None, material_request_sequence

            if (
                not isinstance(raw_fragment_id, str)
                or not raw_fragment_id
            ):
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

            pending = get_pending_count(
                lab,
                raw_fragment_id,
                luminizer,
                conditioner,
                dna_sequencer,
                caster,
                lab_output_fragment_id=fragment_id
            )

            if pending is None:
                return None, material_request_sequence

            try:

                pending += get_stack_count(
                    caster.output.stacks(),
                    fragment_id
                )

            except Exception as error:

                print(
                    "CASTER OUTPUT / EXCHANGE INVENTORY READ FAILED:",
                    str(error)
                )

                return None, material_request_sequence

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

        # Exchange Input is already included in order.in_transit.
        pending = get_pending_count(
            lab,
            fragment_id,
            luminizer,
            conditioner,
            dna_sequencer,
            caster
        )

        if pending is None:
            return None, material_request_sequence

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
