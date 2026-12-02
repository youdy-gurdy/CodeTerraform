# ==========================================
# PRODUCTION RECIPES v1.0
#
# DESIGN:
# - Discover one Smelter and one Fabricator across all outposts.
# - Load unlocked recipes directly from the discovered machines.
# ==========================================


def _find_recipe_machines():

    network = get_component("outpost_network")

    if network is None:
        raise RuntimeError("Outpost Network unavailable")

    found = {
        "smelter": None,
        "fabricator": None,
    }

    for outpost_ref in network.outposts():

        for machine_type in ("smelter", "fabricator"):

            if found[machine_type] is not None:
                continue

            for building in outpost_ref.buildings(machine_type):

                machine = get_component(building.id)

                if machine is None:
                    continue

                found[machine_type] = {
                    "machine": machine,
                    "machine_id": building.id,
                    "outpost_id": outpost_ref.id,
                }

                break

        if (
            found["smelter"] is not None
            and found["fabricator"] is not None
        ):
            break

    for machine_type in ("smelter", "fabricator"):

        if found[machine_type] is None:
            raise RuntimeError(
                machine_type + " not found in any outpost"
            )

    return found


def _collect_recipes(machine, machine_type):

    collected = {}

    for recipe in machine.list_recipes():

        output_item = recipe.output_item

        entry = {
            "recipe": recipe.id,
            "inputs": dict(recipe.inputs or {}),
            "output_item": output_item,
            "output_count": recipe.output_count,
            "duration_game_hours": recipe.duration_game_hours,
            "power_draw": recipe.power_draw,
            "tier": recipe.tier,
        }

        if machine_type == "fabricator":

            entry["fluid_inputs"] = dict(
                getattr(recipe, "fluid_inputs", {}) or {}
            )

        collected[output_item] = entry

    if not collected:
        raise RuntimeError(
            "No unlocked recipes found: " + machine_type
        )

    return collected


def load_recipes():

    recipe_machines = _find_recipe_machines()

    smelter_recipes = _collect_recipes(
        recipe_machines["smelter"]["machine"],
        "smelter",
    )

    fabricator_recipes = _collect_recipes(
        recipe_machines["fabricator"]["machine"],
        "fabricator",
    )

    return {
        "smelter_recipes": smelter_recipes,
        "fabricator_recipes": fabricator_recipes,
        "sources": {
            "smelter": {
                "machine_id": recipe_machines["smelter"]["machine_id"],
                "outpost_id": recipe_machines["smelter"]["outpost_id"],
            },
            "fabricator": {
                "machine_id": recipe_machines["fabricator"]["machine_id"],
                "outpost_id": recipe_machines["fabricator"]["outpost_id"],
            },
        },
    }