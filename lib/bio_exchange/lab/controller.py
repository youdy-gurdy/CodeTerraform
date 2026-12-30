
# ==========================================
# BIO LAB CONTROLLER
# BIOME-INDEPENDENT BIO EXCHANGE PROCESSING
# ==========================================

from bio_exchange.lab.collection import (
    receive_specimen,
    request_collection,
    select_fragment_to_collect,
)
from bio_exchange.lab.routing import (
    receive_caster_material_results,
    resolve_one,
    route_pending_output,
)
from bio_exchange.lab.specimen import process_specimen


# ==========================================
# MAIN
# ==========================================

def run(
    lab,
    poll_interval=5,
    result_timeout=120
):

    print("=== BIO LAB v1.8 ===")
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
    selection_state = {}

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
            material_request_sequence,
            selection_state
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
            sequence,
            selection_state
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
