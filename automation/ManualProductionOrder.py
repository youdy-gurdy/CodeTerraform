# ==========================================
# MANUAL PRODUCTION ORDER v1.2
#
# DESIGN:
# - Route manual production orders to a configured factory.
# - Only consider factories registered for the requested item.
# - Prefer a factory that can produce the requested item now.
# ==========================================

from production.manager.inventory import get_inventory
from production.manager.recipes import load_recipes
from storage.core.destinations import get_destination


ITEM_ID = "glass"
QUANTITY = 10


def get_outpost_number(outpost_id):

    try:
        return int(outpost_id.rsplit("_", 1)[1])
    except Exception:
        return 999999


def get_factory_list(notebook):

    config = notebook.get(
        "production.factories",
        {}
    )

    if not isinstance(config, dict) or not config:
        raise RuntimeError("Invalid factory configuration")

    factories = []

    for factory_key, factory in config.items():

        if not isinstance(factory, dict):
            continue

        outpost_id = factory.get("outpost_id")

        if not isinstance(outpost_id, str) or not outpost_id:
            continue

        factories.append({
            "key": factory_key,
            "outpost_id": outpost_id,
            "config": factory,
        })

    if not factories:
        raise RuntimeError("No configured factories found")

    factories.sort(
        key=lambda factory: get_outpost_number(
            factory["outpost_id"]
        )
    )

    return factories


def is_item_registered(factory, machine_type, item_id):

    config = factory.get("config", {})

    if machine_type == "smelter":

        items = config.get("smelter_items", [])

        return (
            isinstance(items, list)
            and item_id in items
        )

    if machine_type == "fabricator":

        groups = config.get("fabricator_items", {})

        if not isinstance(groups, dict):
            return False

        for group_name in (
            "bulk",
            "stock",
            "on_demand",
        ):

            items = groups.get(group_name, [])

            if (
                isinstance(items, list)
                and item_id in items
            ):
                return True

    return False


def get_registered_factories(
    factories,
    machine_type,
    item_id
):

    registered = []

    for factory in factories:

        if is_item_registered(
            factory,
            machine_type,
            item_id
        ):
            registered.append(factory)

    if not registered:
        raise RuntimeError(
            "Item is not registered in any factory: "
            + item_id
        )

    return registered


def get_recipe(item_id, recipes):

    recipe = recipes["smelter_recipes"].get(item_id)

    if recipe is not None:
        return "smelter", recipe

    recipe = recipes["fabricator_recipes"].get(item_id)

    if recipe is not None:
        return "fabricator", recipe

    return None, None


def has_local_machine(outpost_ref, machine_type):

    try:

        for building in outpost_ref.buildings(machine_type):

            if not getattr(building, "powered", False):
                continue

            if machine_type == "fabricator":

                machine = get_component(building.id)

                if machine is None:
                    continue

            return True

    except Exception:
        return False

    return False


def has_materials(inventory, recipe):

    totals = inventory.get("material_totals", {})
    inputs = recipe.get("inputs", {})

    if not isinstance(totals, dict):
        return False

    if not isinstance(inputs, dict) or not inputs:
        return False

    for material, required in inputs.items():

        available = totals.get(material, 0)

        if available < required:
            return False

    return True


def has_output_space(outpost_id, item_id, recipe, snapshot=None):

    output_count = recipe.get("output_count", 0)

    if output_count <= 0:
        return False

    try:

        result = get_destination(
            outpost_id,
            item_id,
            output_count,
            snapshot=snapshot
        )

    except Exception:
        return False

    if not isinstance(result, dict):
        return False

    return (
        result.get("success", False)
        and result.get("unallocated", output_count) == 0
    )


def can_produce_now(
    factory,
    outpost_refs,
    machine_type,
    recipe,
    item_id
):

    outpost_id = factory["outpost_id"]

    outpost_ref = outpost_refs.get(outpost_id)

    if outpost_ref is None:
        return False

    if not has_local_machine(
        outpost_ref,
        machine_type
    ):
        return False

    inventory = get_inventory(outpost_id)

    if inventory is None:
        return False

    if not has_materials(inventory, recipe):
        return False

    if not has_output_space(
        outpost_id,
        item_id,
        recipe,
        inventory.get("snapshot")
    ):
        return False

    return True


def select_factory(
    factories,
    machine_type,
    recipe,
    item_id
):

    # Only factories registered for this item are candidates.
    candidates = get_registered_factories(
        factories,
        machine_type,
        item_id
    )

    network = get_component("outpost_network")

    if network is None:
        raise RuntimeError("Outpost Network unavailable")

    outpost_refs = {}

    for outpost_ref in network.outposts():
        outpost_refs[outpost_ref.id] = outpost_ref

    for factory in candidates:

        if can_produce_now(
            factory,
            outpost_refs,
            machine_type,
            recipe,
            item_id
        ):
            return factory

    # No registered factory can produce immediately.
    # Use the registered factory with the smallest outpost number.
    return candidates[0]


notebook = get_component("notebook")
comms = get_component("comms")
clock = get_component("clock")

if notebook is None:
    raise RuntimeError("Data Archive unavailable")

if comms is None:
    raise RuntimeError("Comms component unavailable")

if clock is None:
    raise RuntimeError("Clock component unavailable")


if not isinstance(ITEM_ID, str) or not ITEM_ID:
    raise RuntimeError("Invalid ITEM_ID")

if (
    not isinstance(QUANTITY, (int, float))
    or isinstance(QUANTITY, bool)
    or QUANTITY <= 0
):
    raise RuntimeError("Invalid QUANTITY")


factories = get_factory_list(notebook)
recipes = load_recipes(factories[0]["outpost_id"])

machine_type, recipe = get_recipe(
    ITEM_ID,
    recipes
)

if recipe is None:
    raise RuntimeError(
        "No unlocked recipe found for: " + ITEM_ID
    )


factory = select_factory(
    factories,
    machine_type,
    recipe,
    ITEM_ID
)

outpost_id = factory["outpost_id"]

order_id = (
    "manual_"
    + outpost_id
    + "_"
    + str(clock.get_day())
    + "_"
    + str(clock.tick())
)

message = {
    "action": "produce",
    "order_id": order_id,
    "item": ITEM_ID,
    "quantity": QUANTITY,
}

channel = "production.manual." + outpost_id

result = comms.send(
    channel,
    message
)

print(
    "MANUAL ORDER SENT:",
    "ORDER =", order_id,
    "ITEM =", ITEM_ID,
    "QUANTITY =", QUANTITY,
    "OUTPOST =", outpost_id,
    "RESULT =", result
)
