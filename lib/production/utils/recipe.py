# ==========================================
# PRODUCTION
# RECIPE UTILS v1.0
#
# DESIGN:
# - Retrieve current recipe information.
# ==========================================


def get_current_recipe_info(machine):

    try:
        current_recipe = machine.get_recipe()

    except Exception:
        return None, None

    recipe_id = getattr(
        current_recipe,
        "id",
        current_recipe
    )

    recipe = None

    if hasattr(current_recipe, "output_item"):
        recipe = current_recipe

    elif recipe_id:
        try:
            recipe = machine.find_recipe(recipe_id)

        except Exception:
            recipe = None

    output_item = getattr(
        recipe,
        "output_item",
        None
    )

    return recipe_id, output_item