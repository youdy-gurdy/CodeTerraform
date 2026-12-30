# ==========================================
# BIO LAB SPECIMEN PROCESSING
# ANALYSIS, REAGENTS AND EXTRACTION
# ==========================================

from bio_exchange.orders import get_remaining_requirements
from bio_exchange.lab.routing import (
    transfer_reagent_to_lab,
    route_extracted_sample,
    is_volcanic_sample_required,
)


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

    # Analysis may update the specimen's fragment ID.
    # Always refresh both the specimen and its fragment ID.
    specimen = lab.specimen

    if specimen is None:
        return "specimen_missing_after_analysis"

    if specimen.stage != "analyzed":
        return "invalid_specimen_stage"

    fragment_id = specimen.fragment_id

    if not isinstance(fragment_id, str) or not fragment_id:
        return "invalid_fragment_id"

    order = exchange.active_order()

    if order is None:
        return "no_active_order"

    remaining = get_remaining_requirements(order)

    is_required = fragment_id in remaining

    if (
        not is_required
        and lab.outpost.biome == "volcanic"
    ):

        is_required = is_volcanic_sample_required(
            exchange,
            caster,
            fragment_id
        )

        # Unknown Caster state must not be treated as
        # an unnecessary specimen.
        if is_required is None:
            return "caster_state_unavailable"

    if not is_required:

        try:
            result = lab.discard()
        except Exception as error:
            print(
                "UNNEEDED SPECIMEN DISCARD FAILED:",
                str(error)
            )
            return "specimen_discard_failed"

        if result.status != "ok":
            print(
                "UNNEEDED SPECIMEN DISCARD FAILED:",
                result.status
            )
            return "specimen_discard_" + str(result.status)

        print(
            "UNNEEDED SPECIMEN DISCARDED:",
            fragment_id
        )
        return "ok"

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