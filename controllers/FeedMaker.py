# ==========================================
# FEED MAKER
# BALANCED FEED PRODUCTION v1.0
#
# DESIGN:
# - Select the feed with the lowest local stock.
# ==========================================

from storage.core.query import get_outposts_snapshot
from storage.core.destinations import get_destination
from storage.logistics.transfer import execute_transfer


# ------------------------------------------
# SETTINGS
# ------------------------------------------

RETRY_SECONDS = 5
PRODUCTION_TIMEOUT = 3600
TRANSFER_PROPERTIES = None


# ------------------------------------------
# INVENTORY
# ------------------------------------------

def get_outpost_snapshot():

    outpost_id = self.outpost.id

    snapshot = get_outposts_snapshot([
        outpost_id
    ])

    if not snapshot.get("success"):

        raise RuntimeError(
            "Storage Manager inventory scan failed: "
            + str(snapshot.get("errors", []))
        )

    if outpost_id not in snapshot.get("outposts", {}):

        raise RuntimeError(
            "Feed Maker outpost was not found in Storage Manager"
        )

    return snapshot


def get_feed_output_counts():

    counts = {}

    for stack in self.output.stacks():

        item_id = stack.id
        count = stack.count

        if not item_id or count <= 0:
            continue

        counts[item_id] = (
            counts.get(item_id, 0) + count
        )

    return counts


def get_feed_inventory(snapshot):

    outpost_id = self.outpost.id

    outpost = snapshot["outposts"][outpost_id]

    counts = dict(
        outpost.get("material_totals", {})
    )

    output_counts = get_feed_output_counts()

    for item_id, count in output_counts.items():

        counts[item_id] = (
            counts.get(item_id, 0) + count
        )

    return counts


# ------------------------------------------
# RECIPE SELECTION
# ------------------------------------------

def get_recipe_output_item(recipe):

    return recipe.output_item


def get_recipe_output_count(recipe):

    return recipe.output_count


def select_lowest_stock_recipe(snapshot, last_recipe_id):

    recipes = self.list_recipes()

    if not recipes:
        return None

    inventory = get_feed_inventory(snapshot)

    candidates = []

    for recipe in recipes:

        item_id = get_recipe_output_item(recipe)

        count = inventory.get(item_id, 0)

        candidates.append({
            "recipe": recipe,
            "recipe_id": recipe.id,
            "item_id": item_id,
            "count": count,
        })

    lowest_count = min(
        candidate["count"]
        for candidate in candidates
    )

    lowest_candidates = [
        candidate
        for candidate in candidates
        if candidate["count"] == lowest_count
    ]

    # Rotate ties so the first recipe does not always win.
    if last_recipe_id:

        previous_index = -1

        for index, candidate in enumerate(candidates):

            if candidate["recipe_id"] == last_recipe_id:
                previous_index = index
                break

        if previous_index >= 0:

            for offset in range(1, len(candidates) + 1):

                index = (
                    previous_index + offset
                ) % len(candidates)

                candidate = candidates[index]

                if candidate["count"] == lowest_count:

                    return candidate

    return lowest_candidates[0]


# ------------------------------------------
# STORAGE MANAGER SOURCES
# ------------------------------------------

def get_material_sources(snapshot, item_id):

    sources = []

    for equipment in snapshot.get("equipment", []):

        equipment_id = equipment.get("id")

        if not equipment_id:
            continue

        for stack in equipment.get("stacks", []):

            if (
                stack.get("item_id") == item_id
                and stack.get("properties") is None
                and stack.get("count", 0) > 0
            ):

                sources.append({
                    "equipment_id": equipment_id,
                    "count": stack["count"],
                })

    return sources


def get_available_material_count(snapshot, item_id):

    sources = get_material_sources(
        snapshot,
        item_id
    )

    return sum(
        source["count"]
        for source in sources
    )


def check_material_requirements(snapshot, requirements):

    for item_id, required_count in requirements.items():

        available = get_available_material_count(
            snapshot,
            item_id
        )

        if available < required_count:

            return False, {
                "item_id": item_id,
                "required": required_count,
                "available": available,
                "missing": required_count - available,
            }

    return True, None


def transfer_material_to_feed_maker(
    snapshot,
    item_id,
    required_count
):

    sources = get_material_sources(
        snapshot,
        item_id
    )

    remaining = required_count

    for source in sources:

        if remaining <= 0:
            break

        quantity = min(
            remaining,
            source["count"]
        )

        result = execute_transfer(
            source["equipment_id"],
            self.id,
            item_id,
            quantity,
            TRANSFER_PROPERTIES
        )

        if not result.get("success"):

            return False, result

        moved = result.get("moved", 0)

        if moved <= 0:

            return False, result

        remaining -= moved

    if remaining > 0:

        return False, {
            "status": "insufficient_stock",
            "item_id": item_id,
            "remaining": remaining,
        }

    return True, None


def load_recipe_materials(snapshot, requirements):

    # Check every ingredient before moving anything.
    available, shortage = check_material_requirements(
        snapshot,
        requirements
    )

    if not available:
        return False, shortage

    for item_id, required_count in requirements.items():

        success, result = transfer_material_to_feed_maker(
            snapshot,
            item_id,
            required_count
        )

        if not success:
            return False, result

    return True, None


# ------------------------------------------
# OUTPUT TRANSFER
# ------------------------------------------

def export_feed_output():

    exported = 0

    for stack in self.output.stacks():

        item_id = stack.id
        count = stack.count
        properties = stack.properties

        if not item_id or count <= 0:
            continue

        destination_result = get_destination(
            self.outpost.id,
            item_id,
            count,
            properties
        )

        if not destination_result.get("success"):

            self.set_status(
                "No storage destination for " + item_id,
                "warn"
            )

            continue

        remaining = count

        for destination in destination_result.get(
            "destinations",
            []
        ):

            if remaining <= 0:
                break

            destination_id = destination.get(
                "equipment_id"
            )

            quantity = min(
                remaining,
                destination.get("quantity", 0)
            )

            if not destination_id or quantity <= 0:
                continue

            result = execute_transfer(
                self.id,
                destination_id,
                item_id,
                quantity,
                properties
            )

            if not result.get("success"):
                continue

            moved = result.get("moved", 0)

            exported += moved
            remaining -= moved

        if remaining > 0:

            self.set_status(
                "Output storage is full: " + item_id,
                "warn"
            )

    return exported


# ------------------------------------------
# PRODUCTION
# ------------------------------------------

def wait_for_production(recipe):

    expected_output = get_recipe_output_count(
        recipe
    )

    if expected_output <= 0:
        return False

    clock = get_component("clock")

    start_time = clock.elapsed_seconds()

    while True:

        current_output = self.get_output_count()

        if current_output >= expected_output:
            return True

        elapsed = (
            clock.elapsed_seconds() - start_time
        )

        if elapsed >= PRODUCTION_TIMEOUT:

            return False

        sleep(1)


def prepare_recipe(recipe):

    recipe_id = recipe.id

    current_recipe = self.get_recipe()

    if current_recipe != recipe_id:

        if self.get_stockpile_used() > 0:

            return False, {
                "status": "stockpile_not_empty",
                "stockpile": self.get_stockpile(),
            }

        if current_recipe:

            clear_result = self.clear_recipe()

            if clear_result.status != "ok":

                return False, {
                    "status": clear_result.status,
                    "message": clear_result.message,
                }

        set_result = self.set_recipe(recipe_id)

        if set_result.status != "ok":

            return False, {
                "status": set_result.status,
                "message": set_result.message,
            }

    # Read the current recipe inputs from Feed Maker.
    requirements = self.get_recipe_inputs()

    if not requirements:

        return False, {
            "status": "empty_recipe_inputs",
            "recipe_id": recipe_id,
        }

    return True, requirements


def finish_current_recipe(recipe):

    if not wait_for_production(recipe):

        self.set_status(
            "Production timeout: " + recipe.id,
            "warn"
        )

        return False

    # Export completed feed before selecting another recipe.
    export_feed_output()

    if self.get_stockpile_used() > 0:

        self.set_status(
            "Feed Maker still contains ingredients",
            "warn"
        )

        return False

    clear_result = self.clear_recipe()

    if clear_result.status != "ok":

        self.set_status(
            "Could not clear recipe: "
            + str(clear_result.message),
            "warn"
        )

        return False

    return True


# ------------------------------------------
# MAIN LOOP
# ------------------------------------------

last_recipe_id = None

self.set_status(
    "Balanced feed production started",
    "info"
)

while True:

    try:

        # Always export any output left from a previous cycle.
        export_feed_output()

        # Do not change a recipe while old ingredients remain.
        if self.get_stockpile_used() > 0:

            current_recipe_id = self.get_recipe()

            current_recipe = self.find_recipe(
                current_recipe_id
            )

            if current_recipe is None:

                self.set_status(
                    "Existing ingredients need manual inspection",
                    "warn"
                )

                sleep(RETRY_SECONDS)
                continue

            if not finish_current_recipe(current_recipe):

                sleep(RETRY_SECONDS)
                continue

            last_recipe_id = current_recipe_id

            continue

        # Clear an old recipe before choosing the next one.
        current_recipe_id = self.get_recipe()

        if current_recipe_id:

            clear_result = self.clear_recipe()

            if clear_result.status != "ok":

                sleep(RETRY_SECONDS)
                continue

            last_recipe_id = current_recipe_id

        # Read current local inventory.
        snapshot = get_outpost_snapshot()

        # Choose the least-stocked feed.
        selected = select_lowest_stock_recipe(
            snapshot,
            last_recipe_id
        )

        if selected is None:

            self.set_status(
                "No unlocked feed recipes",
                "warn"
            )

            sleep(RETRY_SECONDS)
            continue

        recipe = selected["recipe"]

        self.set_status(
            "Selected: "
            + recipe.name
            + " / stock: "
            + str(selected["count"]),
            "info"
        )

        # Set the selected recipe and read its actual inputs.
        success, requirements = prepare_recipe(
            recipe
        )

        if not success:

            self.set_status(
                "Recipe preparation failed: "
                + str(requirements),
                "warn"
            )

            sleep(RETRY_SECONDS)
            continue

        # Reload inventory immediately before transferring.
        snapshot = get_outpost_snapshot()

        success, result = load_recipe_materials(
            snapshot,
            requirements
        )

        if not success:

            self.clear_recipe()

            self.set_status(
                "Ingredients unavailable: "
                + str(result),
                "warn"
            )

            sleep(RETRY_SECONDS)
            continue

        # Produce exactly one craft.
        if not finish_current_recipe(recipe):

            sleep(RETRY_SECONDS)
            continue

        last_recipe_id = recipe.id

    except Exception as error:

        self.set_status(
            "Feed Maker error: " + str(error),
            "error"
        )

        sleep(RETRY_SECONDS)
