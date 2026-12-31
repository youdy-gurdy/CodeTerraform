# ==========================================
# BIO LAB COLLECTION
# SPECIMEN COLLECTION AND PENDING COUNTS
# ==========================================

from bio_exchange.orders import get_remaining_requirements
from bio_exchange.lab.routing import (
    get_value,
    get_stack_count,
    request_caster_recipe,
    request_caster_materials,
)


# ==========================================
# COLLECTION DIAGNOSTICS
# ==========================================

def get_diagnostic_stacks(port):

    try:
        stacks = port.stacks()

        return [
            {
                "id": stack.id,
                "count": stack.count,
            }
            for stack in stacks
            if stack.count > 0
        ]

    except Exception as error:
        return {"read_error": str(error)}


def get_diagnostic_count(port, fragment_id):

    try:
        return get_stack_count(
            port.stacks(),
            fragment_id
        )

    except Exception as error:
        return {"read_error": str(error)}


def build_collection_diagnostic(
    lab,
    order,
    luminizer,
    conditioner,
    dna_sequencer,
    caster,
    pending_fragment_id,
    lab_output_fragment_id,
    caster_output_fragment_id=None
):

    pending = {}

    specimen = lab.specimen

    pending["lab_specimen"] = (
        1
        if (
            specimen is not None
            and specimen.fragment_id == pending_fragment_id
        )
        else 0
    )

    pending["lab_output"] = get_diagnostic_count(
        lab.output,
        lab_output_fragment_id
    )

    if luminizer is not None:

        pending["luminizer_input"] = get_diagnostic_count(
            luminizer.input,
            pending_fragment_id
        )

        pending["luminizer_output"] = get_diagnostic_count(
            luminizer.output,
            pending_fragment_id
        )

        try:
            chamber = luminizer.chamber

            pending["luminizer_chamber"] = (
                1
                if (
                    chamber is not None
                    and chamber.fragment_id == pending_fragment_id
                )
                else 0
            )

        except Exception as error:
            pending["luminizer_chamber"] = {
                "read_error": str(error)
            }

    if conditioner is not None:

        pending["conditioner_input"] = get_diagnostic_count(
            conditioner.input,
            pending_fragment_id
        )

        pending["conditioner_output"] = get_diagnostic_count(
            conditioner.output,
            pending_fragment_id
        )

        try:
            pending["conditioner_chamber"] = (
                1
                if conditioner.fragment() == pending_fragment_id
                else 0
            )

        except Exception as error:
            pending["conditioner_chamber"] = {
                "read_error": str(error)
            }

    if dna_sequencer is not None:

        pending["dna_sequencer_input"] = get_diagnostic_count(
            dna_sequencer.input,
            pending_fragment_id
        )

        pending["dna_sequencer_output"] = get_diagnostic_count(
            dna_sequencer.output,
            pending_fragment_id
        )

        try:
            chamber = dna_sequencer.chamber

            pending["dna_sequencer_chamber"] = (
                1
                if (
                    chamber is not None
                    and chamber.fragment_id == pending_fragment_id
                )
                else 0
            )

        except Exception as error:
            pending["dna_sequencer_chamber"] = {
                "read_error": str(error)
            }

    if caster is not None:

        pending["caster_input"] = get_diagnostic_count(
            caster.input,
            pending_fragment_id
        )

        try:
            pending["caster_chamber"] = (
                1
                if caster.fragment() == pending_fragment_id
                else 0
            )

        except Exception as error:
            pending["caster_chamber"] = {
                "read_error": str(error)
            }

        output_fragment_id = (
            caster_output_fragment_id
            if caster_output_fragment_id is not None
            else lab_output_fragment_id
        )

        pending["caster_output"] = get_diagnostic_count(
            caster.output,
            output_fragment_id
        )

    try:
        order_state = {
            "id": get_value(order, "id"),
            "status": get_value(order, "status"),
            "requires": get_value(order, "requires"),
            "delivered": get_value(order, "delivered"),
            "in_transit": get_value(order, "in_transit"),
            "remaining": get_remaining_requirements(order),
            "required_genes": get_value(order, "required_genes"),
        }

    except Exception as error:
        order_state = {"read_error": str(error)}

    try:
        lab_specimen = None

        if specimen is not None:
            lab_specimen = {
                "fragment_id": specimen.fragment_id,
                "stage": specimen.stage,
                "recipe": specimen.recipe,
            }

    except Exception as error:
        lab_specimen = {"read_error": str(error)}

    try:
        lab_output = get_diagnostic_stacks(lab.output)
    except Exception as error:
        lab_output = {"read_error": str(error)}

    caster_state = None

    if caster is not None:

        try:
            caster_state = {
                "recipe": caster.recipe(),
                "required_fragment": caster.required_fragment(),
                "chamber_fragment": caster.fragment(),
                "materials": caster.materials(),
                "input": get_diagnostic_stacks(caster.input),
                "output": get_diagnostic_stacks(caster.output),
            }

        except Exception as error:
            caster_state = {"read_error": str(error)}

    return {
        "order": order_state,
        "lab_specimen": lab_specimen,
        "lab_output": lab_output,
        "pending_by_location": pending,
        "caster": caster_state,
    }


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
    sequence,
    selection_state=None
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

    if selection_state is None:
        selection_state = {}

    clock = get_component("clock")
    day = clock.get_day() if clock is not None else "?"
    tick = clock.tick() if clock is not None else "?"

    payload = {
        "request_id": request_id,
        "fragment_id": fragment_id,
        "reply_channel": result_channel,
        "order_id": selection_state.get("order_id"),
        "reason": selection_state.get("reason", "required_fragment"),
        "remaining": selection_state.get("remaining"),
        "pending": selection_state.get("pending"),
        "needed": selection_state.get("needed"),
        "request_day": day,
        "request_tick": tick,
    }

    sent = comms.send(
        command_channel,
        payload
    )

    if get_value(sent, "status") != "ok":

        print(
            "[COLLECT-WARN] request_send_failed",
            "lab=" + lab.id,
            "collector=" + collector.id,
            "fragment=" + fragment_id,
            "request=" + request_id
        )

        return "send_failed", sequence

    diagnostic = selection_state.get("diagnostic")

    if isinstance(diagnostic, dict):

        diagnostic["collector"] = collector.id
        diagnostic["collector_cargo"] = collector.cargo

    print(
        "[COLLECT-DECISION]",
        {
            "day": day,
            "tick": tick,
            "request_id": request_id,
            "lab": lab.id,
            "collector": collector.id,
            "order_id": payload["order_id"],
            "fragment": fragment_id,
            "reason": payload["reason"],
            "remaining": payload["remaining"],
            "pending": payload["pending"],
            "needed": payload["needed"],
            "diagnostic": diagnostic,
        }
    )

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

                        return status, sequence

        if (
            lab.specimen is None
            and collector.cargo is not None
        ):

            return "collected", sequence

        sleep(poll_interval)
        elapsed += poll_interval

    if (
        lab.specimen is None
        and collector.cargo is not None
    ):

        return "collected", sequence

    print(
        "[COLLECT-WARN] request_timeout",
        "collector=" + collector.id,
        "fragment=" + fragment_id,
        "request=" + request_id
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
        During Caster processing this must be the raw fragment ID,
        not the target output recipe ID.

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
    material_request_sequence=0,
    selection_state=None
):

    if material_request_state is None:
        material_request_state = {}

    if selection_state is None:
        selection_state = {}

    selection_state.clear()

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

            # Lab Output contains the collected raw fragment.
            # Count it using raw_fragment_id, not the target recipe ID.
            pending = get_pending_count(
                lab,
                raw_fragment_id,
                luminizer,
                conditioner,
                dna_sequencer,
                caster,
                lab_output_fragment_id=raw_fragment_id
            )

            if pending is None:
                return None, material_request_sequence

            # Caster Output contains the completed target product.
            # It must be counted separately using fragment_id.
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

            if needed > 0:

                selection_state.update({
                    "order_id": get_value(order, "id"),
                    "reason": "caster_raw_material_required",
                    "remaining": remaining,
                    "pending": pending,
                    "needed": needed,
                    "diagnostic": build_collection_diagnostic(
                        lab,
                        order,
                        luminizer,
                        conditioner,
                        dna_sequencer,
                        caster,
                        raw_fragment_id,
                        raw_fragment_id,
                        fragment_id
                    ),
                })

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

        if needed > 0:

            selection_state.update({
                "order_id": get_value(order, "id"),
                "reason": "required_fragment",
                "remaining": remaining,
                "pending": pending,
                "needed": needed,
                "diagnostic": build_collection_diagnostic(
                    lab,
                    order,
                    luminizer,
                    conditioner,
                    dna_sequencer,
                    caster,
                    fragment_id,
                    fragment_id
                ),
            })

            return fragment_id, material_request_sequence

    return None, material_request_sequence