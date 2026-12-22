# ============================================================
# SEED MAKER CONTROLLER v1.1
#
# DESIGN:
# - Continuously produce known seeds with low Warehouse stock.
# - Prioritize the seed with the lowest current stock.
# - Resume partially loaded recipes after restart.
# - Reuse existing input samples and load only missing samples.
# - Skip recipes whose missing samples are unavailable.
# - Verify all three samples before starting production.
# - Load samples from local Warehouses through Storage Manager.
# - Return produced seeds to a local Warehouse through Storage Manager.
# - Detect the Seed Maker's Outpost automatically.
# - Allow multiple Seed Makers to operate independently.
# ============================================================

from storage.core.query import get_outposts_snapshot
from storage.core.destinations import get_destination
from storage.logistics.transfer import execute_transfer


TARGET_STOCK = 1800
SAMPLE_QUANTITY = 1
COMBINATION_SIZE = 3

POLL_INTERVAL = 3


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    try:
        return getattr(obj, key)
    except Exception:
        return default


def get_machine_outpost_id(machine):

    outpost = get_value(machine, "outpost")
    outpost_id = get_value(outpost, "id")

    if (
        not isinstance(outpost_id, str)
        or not outpost_id
    ):
        return None

    return outpost_id


def get_warehouse_equipment(snapshot, outpost_id):

    equipment_list = get_value(
        snapshot,
        "equipment",
        []
    )

    warehouses = []

    for equipment in equipment_list:

        if get_value(equipment, "type") != "warehouse":
            continue

        if get_value(equipment, "outpost_id") != outpost_id:
            continue

        if get_value(equipment, "powered", False) is not True:
            continue

        warehouses.append(equipment)

    return warehouses


def get_valid_stack_count(stack):

    count = get_value(stack, "count", 0)

    if (
        not isinstance(count, int)
        or isinstance(count, bool)
        or count < 0
    ):
        return None

    return count


def get_seed_stock(warehouses):

    stock = {}

    for warehouse in warehouses:

        stacks = get_value(
            warehouse,
            "stacks",
            []
        )

        for stack in stacks:

            item_id = get_value(stack, "item_id")
            properties = get_value(stack, "properties")
            count = get_valid_stack_count(stack)

            if (
                not isinstance(item_id, str)
                or not item_id
                or properties is not None
                or count is None
                or count <= 0
            ):
                continue

            stock[item_id] = (
                stock.get(item_id, 0) + count
            )

    return stock


def get_source_warehouse(
    warehouses,
    item_id
):

    candidates = []

    for warehouse in warehouses:

        available = 0

        stacks = get_value(
            warehouse,
            "stacks",
            []
        )

        for stack in stacks:

            if get_value(stack, "item_id") != item_id:
                continue

            if get_value(stack, "properties") is not None:
                continue

            count = get_valid_stack_count(stack)

            if count is None:
                return None

            available += count

        if available >= SAMPLE_QUANTITY:

            candidates.append({
                "id": get_value(warehouse, "id"),
                "count": available,
            })

    candidates.sort(
        key=lambda entry: entry["count"],
        reverse=True
    )

    if not candidates:
        return None

    return candidates[0]["id"]


def get_recipe_list(machine):

    recipes = []

    for recipe in machine.recipes():

        seed_id = get_value(recipe, "seed_id")
        blend = get_value(recipe, "blend", [])

        if (
            not isinstance(seed_id, str)
            or not seed_id
            or not isinstance(blend, (list, tuple))
            or len(blend) != COMBINATION_SIZE
        ):
            continue

        if not all(
            isinstance(item_id, str) and item_id
            for item_id in blend
        ):
            continue

        if len(set(blend)) != COMBINATION_SIZE:
            continue

        recipes.append({
            "seed_id": seed_id,
            "blend": list(blend),
        })

    return recipes


def select_target_recipe(
    warehouses,
    recipes,
    existing_inputs
):

    seed_stock = get_seed_stock(warehouses)
    sample_stock = seed_stock

    recovering = bool(existing_inputs)

    candidates = []

    for recipe in recipes:

        seed_id = recipe["seed_id"]
        blend = recipe["blend"]
        current_stock = seed_stock.get(seed_id, 0)

        # Existing input must belong to the recipe.
        if not set(existing_inputs.keys()).issubset(
            set(blend)
        ):
            continue

        # A partially loaded recipe must be completed even
        # if another controller has already reached the target.
        if not recovering and current_stock >= TARGET_STOCK:
            continue

        candidates.append({
            "seed_id": seed_id,
            "blend": blend,
            "stock": current_stock,
        })

    candidates.sort(
        key=lambda entry: (
            entry["stock"],
            entry["seed_id"]
        )
    )

    for candidate in candidates:

        missing_samples = []

        for item_id in candidate["blend"]:

            # Samples already inside the machine do not
            # need another Warehouse transfer.
            if item_id in existing_inputs:
                continue

            available = sample_stock.get(item_id, 0)

            if available < SAMPLE_QUANTITY:

                missing_samples.append({
                    "item_id": item_id,
                    "available": available,
                })

        if missing_samples:

            for missing in missing_samples:

                print(
                    "SEED RECIPE SKIPPED:",
                    candidate["seed_id"],
                    "SAMPLE:",
                    missing["item_id"],
                    "AVAILABLE:",
                    missing["available"],
                    "REQUIRED:",
                    SAMPLE_QUANTITY
                )

            continue

        if recovering:

            print(
                "SEED RECIPE RECOVERY:",
                candidate["seed_id"],
                "EXISTING INPUTS:",
                len(existing_inputs)
            )
        else:

            print(
                "SEED RECIPE SELECTED:",
                candidate["seed_id"],
                "CURRENT STOCK:",
                candidate["stock"]
            )

        return candidate

    if recovering:

        print(
            "SEED MAKER WAITING:",
            "NO RECIPE MATCHES EXISTING INPUT"
        )

    elif candidates:

        print(
            "SEED MAKER WAITING:",
            "NO RECIPE HAS ALL REQUIRED SAMPLES"
        )

    return None


def get_output_seed(machine):

    stacks = []

    for stack in machine.output.stacks():

        item_id = get_value(stack, "id")
        count = get_valid_stack_count(stack)
        properties = get_value(stack, "properties")

        if (
            not isinstance(item_id, str)
            or not item_id
            or count is None
        ):
            return None

        if count <= 0:
            continue

        if properties is not None:
            return None

        stacks.append({
            "item_id": item_id,
            "count": count,
        })

    if len(stacks) != 1:
        return None

    if stacks[0]["count"] != 1:
        return None

    return stacks[0]["item_id"]


def transfer_output(machine, outpost_id):

    seed_id = get_output_seed(machine)

    if seed_id is None:
        print("SEED MAKER ERROR: INVALID OUTPUT")
        return False

    try:

        snapshot = get_outposts_snapshot([outpost_id])

    except Exception as error:

        print(
            "SEED MAKER OUTPUT SCAN ERROR:",
            str(error)
        )

        return False

    if (
        not get_value(snapshot, "success", False)
        or get_value(snapshot, "errors", [])
        or outpost_id not in get_value(
            snapshot,
            "scanned_outposts",
            []
        )
    ):
        print("SEED MAKER OUTPUT SCAN FAILED")
        return False

    destination_result = get_destination(
        outpost_id,
        seed_id,
        1,
        None,
        ("warehouse",),
        snapshot
    )

    if (
        not get_value(destination_result, "success", False)
        or get_value(destination_result, "allocated") != 1
    ):
        print(
            "SEED MAKER OUTPUT DESTINATION FAILED:",
            seed_id
        )
        return False

    destinations = get_value(
        destination_result,
        "destinations",
        []
    )

    if len(destinations) != 1:
        return False

    destination_id = get_value(
        destinations[0],
        "equipment_id"
    )

    if not destination_id:
        return False

    result = execute_transfer(
        machine.id,
        destination_id,
        seed_id,
        1,
        None
    )

    moved = get_value(result, "moved", 0)

    if (
        not get_value(result, "success", False)
        or not isinstance(moved, int)
        or isinstance(moved, bool)
        or moved != 1
    ):
        print(
            "SEED MAKER OUTPUT TRANSFER FAILED:",
            seed_id
        )
        return False

    print("SEED STORED:", seed_id)

    return True


def clear_output(machine, outpost_id):

    if machine.get_output_count() <= 0:
        return True

    return transfer_output(
        machine,
        outpost_id
    )


def get_input_counts(machine):

    counts = {}

    for stack in machine.input.stacks():

        item_id = get_value(stack, "id")
        count = get_valid_stack_count(stack)
        properties = get_value(stack, "properties")

        if count is None:
            return None

        if count <= 0:
            continue

        if (
            not isinstance(item_id, str)
            or not item_id
            or properties is not None
        ):
            return None

        counts[item_id] = (
            counts.get(item_id, 0) + count
        )

    return counts


def input_matches_blend(machine, blend):

    counts = get_input_counts(machine)

    if counts is None:
        return False

    if len(counts) != COMBINATION_SIZE:
        return False

    if set(counts.keys()) != set(blend):
        return False

    for item_id in blend:

        if counts.get(item_id) != SAMPLE_QUANTITY:
            return False

    return True


def load_blend(
    machine,
    blend,
    warehouses
):

    existing_inputs = get_input_counts(machine)

    if existing_inputs is None:
        return False

    if len(existing_inputs) > COMBINATION_SIZE:
        return False

    for item_id, count in existing_inputs.items():

        if count != SAMPLE_QUANTITY:
            return False

        if item_id not in blend:
            return False

    missing_samples = []

    # Preflight only the samples that are not already loaded.
    for item_id in blend:

        if item_id in existing_inputs:
            continue

        source_id = get_source_warehouse(
            warehouses,
            item_id
        )

        if source_id is None:

            print(
                "SEED SAMPLE UNAVAILABLE:",
                item_id
            )

            return False

        missing_samples.append({
            "item_id": item_id,
            "source_id": source_id,
        })

    # Load only missing samples.
    for sample in missing_samples:

        item_id = sample["item_id"]
        source_id = sample["source_id"]

        result = execute_transfer(
            source_id,
            machine.id,
            item_id,
            SAMPLE_QUANTITY,
            None
        )

        moved = get_value(result, "moved", 0)

        if (
            not get_value(result, "success", False)
            or not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved != SAMPLE_QUANTITY
        ):

            print(
                "SEED SAMPLE TRANSFER FAILED:",
                item_id,
                "SOURCE:",
                source_id
            )

            return False

        print(
            "SEED SAMPLE LOADED:",
            item_id
        )

    return input_matches_blend(
        machine,
        blend
    )


def produce(
    machine,
    recipe,
    outpost_id
):

    seed_id = recipe["seed_id"]
    blend = recipe["blend"]

    if not input_matches_blend(machine, blend):
        print("SEED MAKER ERROR: INPUT MISMATCH")
        return False

    print(
        "SEED PRODUCTION START:",
        seed_id,
        "STOCK TARGET:",
        TARGET_STOCK
    )

    try:

        result = machine.combine(blend)

    except Exception as error:

        print(
            "SEED MAKER COMBINE ERROR:",
            str(error)
        )

        return False

    status = get_value(result, "status")

    if status == "busy":
        return True

    if status == "locked":
        print("SEED MAKER ERROR: RESEARCH LOCKED")
        return False

    if status == "missing_life_forms":
        print("SEED MAKER ERROR: INPUT MISMATCH")
        return False

    if status == "output_full":
        print("SEED MAKER ERROR: OUTPUT FULL")
        return False

    if status != "seed_found":

        print(
            "SEED MAKER ERROR: UNEXPECTED RESULT:",
            status
        )

        return False

    while machine.is_running():
        sleep(POLL_INTERVAL)

    output_seed = get_output_seed(machine)

    if output_seed != seed_id:

        print(
            "SEED MAKER ERROR: OUTPUT MISMATCH",
            "EXPECTED:",
            seed_id,
            "ACTUAL:",
            output_seed
        )

        return False

    return transfer_output(
        machine,
        outpost_id
    )


def run():

    machine = self

    outpost_id = get_machine_outpost_id(machine)

    if outpost_id is None:

        print(
            "SEED MAKER STOP:",
            "MACHINE OUTPOST COULD NOT BE RESOLVED"
        )

        return

    try:
        recipes = get_recipe_list(machine)
    except Exception as error:

        print(
            "SEED MAKER STOP: RECIPE READ ERROR:",
            str(error)
        )

        return

    if not recipes:

        print("SEED MAKER STOP: NO KNOWN RECIPES")
        return

    print(
        "SEED MAKER CONTROLLER START:",
        machine.id,
        "OUTPOST:",
        outpost_id
    )

    print("KNOWN RECIPES:", len(recipes))
    print("TARGET STOCK:", TARGET_STOCK)

    while True:

        try:

            if machine.is_running():

                sleep(POLL_INTERVAL)
                continue

            if machine.get_output_count() > 0:

                if not clear_output(
                    machine,
                    outpost_id
                ):
                    sleep(POLL_INTERVAL)
                    continue

            existing_inputs = get_input_counts(machine)

            if existing_inputs is None:

                print(
                    "SEED MAKER WAITING:",
                    "INVALID INPUT STATE"
                )

                sleep(POLL_INTERVAL)
                continue

            if (
                len(existing_inputs) > COMBINATION_SIZE
                or any(
                    count != SAMPLE_QUANTITY
                    for count in existing_inputs.values()
                )
            ):

                print(
                    "SEED MAKER WAITING:",
                    "INPUT CANNOT BE RECOVERED"
                )

                sleep(POLL_INTERVAL)
                continue

            try:

                snapshot = get_outposts_snapshot(
                    [outpost_id]
                )

            except Exception as error:

                print(
                    "SEED MAKER INVENTORY SCAN ERROR:",
                    str(error)
                )

                sleep(POLL_INTERVAL)
                continue

            if (
                not get_value(snapshot, "success", False)
                or get_value(snapshot, "errors", [])
                or outpost_id not in get_value(
                    snapshot,
                    "scanned_outposts",
                    []
                )
            ):

                print(
                    "SEED MAKER WAITING:",
                    "INVENTORY SCAN FAILED"
                )

                sleep(POLL_INTERVAL)
                continue

            warehouses = get_warehouse_equipment(
                snapshot,
                outpost_id
            )

            if not warehouses:

                print(
                    "SEED MAKER WAITING:",
                    "NO POWERED LOCAL WAREHOUSE"
                )

                sleep(POLL_INTERVAL)
                continue

            recipe = select_target_recipe(
                warehouses,
                recipes,
                existing_inputs
            )

            if recipe is None:

                sleep(POLL_INTERVAL)
                continue

            if not load_blend(
                machine,
                recipe["blend"],
                warehouses
            ):

                print(
                    "SEED MAKER WAITING:",
                    "SAMPLE LOADING FAILED",
                    recipe["seed_id"]
                )

                sleep(POLL_INTERVAL)
                continue

            if not produce(
                machine,
                recipe,
                outpost_id
            ):
                sleep(POLL_INTERVAL)
                continue

        except Exception as error:

            print(
                "SEED MAKER ERROR:",
                str(error)
            )

            sleep(POLL_INTERVAL)


run()
