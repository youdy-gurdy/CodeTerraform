# ==========================================
# PRODUCTION RECIPES v1.2
# ==========================================


def _find_recipe_machines(outpost_id):

    if not isinstance(outpost_id, str) or not outpost_id:
        raise RuntimeError("Invalid recipe source outpost ID")

    outpost = get_component(outpost_id)

    if outpost is None:
        raise RuntimeError(
            "Recipe source outpost unavailable: " + outpost_id
        )

    found = {
        "smelter": None,
        "fabricator": None,
        "fuel_assembler": None,
    }

    for machine_type in (
        "smelter",
        "fabricator",
        "fuel_assembler",
    ):

        for building in outpost.buildings(machine_type):

            machine = get_component(building.id)

            if machine is None:
                continue

            found[machine_type] = {
                "machine": machine,
                "machine_id": building.id,
                "outpost_id": outpost_id,
            }

            break

    for machine_type in ("smelter", "fabricator"):

        if found[machine_type] is None:
            raise RuntimeError(
                machine_type + " not found at outpost: " + outpost_id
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


def load_recipes(outpost_id):

    recipe_machines = _find_recipe_machines(outpost_id)

    smelter_recipes = _collect_recipes(
        recipe_machines["smelter"]["machine"],
        "smelter",
    )

    fabricator_recipes = _collect_recipes(
        recipe_machines["fabricator"]["machine"],
        "fabricator",
    )

    fuel_assembler_recipes = {}

    fuel_assembler_source = recipe_machines["fuel_assembler"]

    if fuel_assembler_source is not None:

        fuel_assembler_recipes = _collect_recipes(
            fuel_assembler_source["machine"],
            "fuel_assembler",
        )

    return {
        "smelter_recipes": smelter_recipes,
        "fabricator_recipes": fabricator_recipes,
        "fuel_assembler_recipes": fuel_assembler_recipes,
        "sources": {
            "smelter": {
                "machine_id": recipe_machines["smelter"]["machine_id"],
                "outpost_id": recipe_machines["smelter"]["outpost_id"],
            },
            "fabricator": {
                "machine_id": recipe_machines["fabricator"]["machine_id"],
                "outpost_id": recipe_machines["fabricator"]["outpost_id"],
            },
            "fuel_assembler": (
                {
                    "machine_id": fuel_assembler_source["machine_id"],
                    "outpost_id": fuel_assembler_source["outpost_id"],
                }
                if fuel_assembler_source is not None
                else None
            ),
        },
    }