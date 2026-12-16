# ==========================================
# SEED RECIPE DISCOVERY v1.1
# Exhaustive life-form combination discovery
# ==========================================

from itertools import combinations

from storage.core.query import get_outposts_snapshot
from storage.core.destinations import get_destination
from storage.logistics.transfer import execute_transfer


OUTPOST_ID = "outpost_11"
ARCHIVE_KEY = "seed_maker.search"

SAMPLE_QUANTITY = 1
COMBINATION_SIZE = 3
WAIT_INTERVAL = 3
OUTPUT_WAIT_LIMIT = 20

STATE_VERSION = 1


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_item_count(container, item_id, properties=None):

    total = 0

    for stack in container.stacks():

        if stack.id != item_id:
            continue

        if properties is not None and getattr(stack, "properties", None) != properties:
            continue

        total += stack.count

    return total


def make_initial_state(life_forms):

    return {
        "version": STATE_VERSION,
        "life_forms": list(life_forms),
        "next_index": 0,
        "current": None,
        "found": [],
        "stats": {
            "tested": 0,
            "sludge": 0,
            "seeds": 0,
        },
    }


def copy_state(state):

    return {
        "version": state.get("version"),
        "life_forms": list(state.get("life_forms", [])),
        "next_index": state.get("next_index", 0),
        "current": (
            dict(state["current"])
            if isinstance(state.get("current"), dict)
            else None
        ),
        "found": [
            {
                "index": entry.get("index"),
                "seed_id": entry.get("seed_id"),
                "species": entry.get("species"),
                "blend": list(entry.get("blend", [])),
            }
            for entry in state.get("found", [])
            if isinstance(entry, dict)
        ],
        "stats": {
            "tested": state.get("stats", {}).get("tested", 0),
            "sludge": state.get("stats", {}).get("sludge", 0),
            "seeds": state.get("stats", {}).get("seeds", 0),
        },
    }


def mutate_state(notebook, updater):

    def transaction_updater(current):

        if not isinstance(current, dict):
            current = make_initial_state(SELF_LIFE_FORMS)
        else:
            current = copy_state(current)

        return updater(current)

    while True:

        result = notebook.transaction(
            ARCHIVE_KEY,
            make_initial_state(SELF_LIFE_FORMS),
            transaction_updater
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(1)
            continue

        if status != "ok":
            return None

        return notebook.get(ARCHIVE_KEY, None)


def save_current_state(notebook, state_name, **values):

    def updater(state):

        current = state.get("current")

        if not isinstance(current, dict):
            return state

        current["state"] = state_name
        current.update(values)

        return state

    return mutate_state(notebook, updater)


def get_input_counts(machine):

    counts = {}

    for stack in machine.input.stacks():

        item_id = get_value(stack, "id")
        count = get_value(stack, "count", 0)
        properties = get_value(stack, "properties")

        if not item_id or count <= 0:
            continue

        if properties is not None:
            return None

        if (
            not isinstance(count, int)
            or isinstance(count, bool)
        ):
            return None

        counts[item_id] = counts.get(item_id, 0) + count

    return counts


def input_matches_blend(machine, blend):

    counts = get_input_counts(machine)

    if counts is None or len(counts) != COMBINATION_SIZE:
        return False

    if set(counts.keys()) != set(blend):
        return False

    for item_id in blend:

        if counts.get(item_id) != SAMPLE_QUANTITY:
            return False

    return True


def input_is_empty(machine):

    counts = get_input_counts(machine)

    return counts == {}


def get_output_seed(machine):

    found = []

    for stack in machine.output.stacks():

        item_id = get_value(stack, "id")
        count = get_value(stack, "count", 0)

        if not item_id or count <= 0:
            continue

        if (
            not isinstance(count, int)
            or isinstance(count, bool)
        ):
            return None, "invalid_output_count"

        found.append((item_id, count))

    if not found:
        return None, None

    if len(found) != 1 or found[0][1] != 1:
        return None, "unexpected_output"

    return found[0][0], None


def get_source_warehouse(item_id):

    snapshot = get_outposts_snapshot(
        [OUTPOST_ID]
    )

    if (
        not snapshot.get("success", False)
        or snapshot.get("errors")
    ):
        return None

    candidates = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != OUTPOST_ID:
            continue

        if equipment.get("type") != "warehouse":
            continue

        available = 0

        for stack in equipment.get("stacks", []):

            if (
                stack.get("item_id") == item_id
                and stack.get("properties") is None
            ):
                count = stack.get("count", 0)

                if isinstance(count, int) and count > 0:
                    available += count

        if available > 0:

            candidates.append({
                "id": equipment.get("id"),
                "count": available,
            })

    candidates.sort(
        key=lambda entry: entry["count"],
        reverse=True
    )

    if not candidates:
        return None

    return candidates[0]["id"]


def load_current_blend(machine, notebook, current):

    blend = current.get("blend", [])

    counts = get_input_counts(machine)

    if counts is None:
        print("SEED MAKER STOP: INVALID INPUT STACK")
        return False

    for item_id, count in counts.items():

        if item_id not in blend or count != SAMPLE_QUANTITY:
            print("SEED MAKER STOP: UNEXPECTED INPUT CONTENTS")
            return False

    for item_id in blend:

        counts = get_input_counts(machine)

        if counts is None:
            print("SEED MAKER STOP: INVALID INPUT STACK")
            return False

        if counts.get(item_id, 0) == SAMPLE_QUANTITY:
            continue

        if counts.get(item_id, 0) != 0:
            print("SEED MAKER STOP: PARTIAL SAMPLE QUANTITY")
            return False

        source_id = get_source_warehouse(item_id)

        if source_id is None:
            return True

        result = execute_transfer(
            source_id,
            machine.id,
            item_id,
            SAMPLE_QUANTITY,
            None
        )

        if (
            not result.get("success", False)
            or result.get("moved") != SAMPLE_QUANTITY
        ):
            return True

    if not input_matches_blend(machine, blend):
        return True

    saved = save_current_state(
        notebook,
        "ready"
    )

    return saved is not None


def find_recipe_details(machine, seed_id, blend):

    for recipe in machine.recipes():

        recipe_seed = get_value(recipe, "seed_id")
        recipe_blend = get_value(recipe, "blend", [])

        if (
            recipe_seed == seed_id
            and set(recipe_blend) == set(blend)
        ):
            return get_value(recipe, "species")

    return None


def record_seed_result(
    notebook,
    current,
    seed_id,
    species
):

    def updater(state):

        active = state.get("current")

        if not isinstance(active, dict):
            return state

        if not active.get("recorded", False):

            entry = {
                "index": active.get("index"),
                "seed_id": seed_id,
                "species": species,
                "blend": list(active.get("blend", [])),
            }

            state["found"].append(entry)
            state["stats"]["tested"] += 1
            state["stats"]["seeds"] += 1

        active["state"] = "output_pending"
        active["seed_id"] = seed_id
        active["species"] = species
        active["recorded"] = True

        return state

    return mutate_state(notebook, updater)


def complete_sludge(notebook):

    def updater(state):

        active = state.get("current")

        if not isinstance(active, dict):
            return state

        if not active.get("recorded", False):
            state["stats"]["tested"] += 1
            state["stats"]["sludge"] += 1

        state["next_index"] = active["index"] + 1
        state["current"] = None

        return state

    return mutate_state(notebook, updater)


def complete_seed(notebook):

    def updater(state):

        active = state.get("current")

        if not isinstance(active, dict):
            return state

        state["next_index"] = active["index"] + 1
        state["current"] = None

        return state

    return mutate_state(notebook, updater)


def process_completed_trial(machine, notebook, current):

    seed_id, output_error = get_output_seed(machine)

    if output_error:
        print("SEED MAKER STOP: UNEXPECTED OUTPUT CONTENTS")
        return False

    if seed_id is not None:

        species = current.get("species")

        if not species:
            species = find_recipe_details(
                machine,
                seed_id,
                current.get("blend", [])
            )

        result = record_seed_result(
            notebook,
            current,
            seed_id,
            species
        )

        if result is None:
            return True

        print(
            "SEED FOUND:",
            seed_id,
            "SPECIES:",
            species,
            "BLEND:",
            current.get("blend")
        )

        return True

    if current.get("result_status") == "seed_found":

        def updater(state):
            active = state.get("current")

            if isinstance(active, dict):
                active["output_wait_cycles"] = (
                    active.get("output_wait_cycles", 0) + 1
                )

            return state

        updated = mutate_state(notebook, updater)

        if updated is None:
            return True

        active = updated.get("current", {})
        wait_cycles = active.get("output_wait_cycles", 0)

        if wait_cycles >= OUTPUT_WAIT_LIMIT:
            print("SEED MAKER STOP: SEED OUTPUT TIMEOUT")
            return False

        return True

    if current.get("result_status") == "sludge":
        return complete_sludge(notebook) is not None

    if (
        current.get("accepted", False)
        or current.get("state") == "dispatching"
    ):
        return complete_sludge(notebook) is not None

    print("SEED MAKER STOP: TRIAL RESULT UNRESOLVED")
    return False


def transfer_pending_seed(machine, notebook, current):

    seed_id, output_error = get_output_seed(machine)

    if output_error:
        print("SEED MAKER STOP: UNEXPECTED SEED OUTPUT")
        return False

    if seed_id is None:

        if current.get("transfer_verified", False):
            return complete_seed(notebook) is not None

        destination_id = current.get("destination_id")
        before_count = current.get("destination_before_count")

        if destination_id and isinstance(before_count, int):

            destination = get_component(destination_id)

            if destination is not None:

                after_count = get_item_count(
                    destination,
                    current.get("seed_id"),
                    None
                )

                if after_count >= before_count + 1:
                    return complete_seed(notebook) is not None

        print("SEED MAKER STOP: SEED OUTPUT EMPTY WITHOUT VERIFIED DELIVERY")
        return False

    if current.get("transfer_verified", False):
        return True

    expected_seed = current.get("seed_id")

    if expected_seed and expected_seed != seed_id:
        print("SEED MAKER STOP: OUTPUT SEED MISMATCH")
        return False

    destination_id = current.get("destination_id")

    if not destination_id:

        destination_result = get_destination(
            OUTPOST_ID,
            seed_id,
            1,
            None,
            ("warehouse",)
        )

        if (
            not destination_result.get("success", False)
            or destination_result.get("allocated") != 1
        ):
            return True

        destinations = destination_result.get("destinations", [])

        if (
            len(destinations) != 1
            or destinations[0].get("equipment_type") != "warehouse"
        ):
            return True

        destination_id = destinations[0].get("equipment_id")

        if not destination_id:
            return True

        destination = get_component(destination_id)

        if destination is None:
            return True

        before_count = get_item_count(
            destination,
            seed_id,
            None
        )

        saved = save_current_state(
            notebook,
            "output_pending",
            seed_id=seed_id,
            destination_id=destination_id,
            destination_before_count=before_count,
            transfer_verified=False
        )

        if saved is None:
            return True

    result = execute_transfer(
        machine.id,
        destination_id,
        seed_id,
        1,
        None
    )

    if (
        result.get("success", False)
        and result.get("moved") == 1
    ):

        saved = save_current_state(
            notebook,
            "output_pending",
            transfer_verified=True
        )

        if saved is None:
            return True

        remaining_seed, remaining_error = get_output_seed(machine)

        if remaining_error:
            print("SEED MAKER STOP: OUTPUT VERIFICATION FAILED")
            return False

        if remaining_seed is None:
            return complete_seed(notebook) is not None

    return True


def start_trial(machine, notebook, current):

    if machine.is_running():
        return save_current_state(
            notebook,
            "running",
            accepted=input_is_empty(machine)
        ) is not None

    if not input_matches_blend(machine, current.get("blend", [])):
        print("SEED MAKER STOP: INPUT DOES NOT MATCH CURRENT BLEND")
        return False

    saved = save_current_state(
        notebook,
        "dispatching",
        result_status=None,
        seed_id=None,
        species=None,
        recorded=False
    )

    if saved is None:
        return True

    try:
        result = machine.combine(
            list(current["blend"])
        )
    except Exception as error:
        print("SEED MAKER COMBINE ERROR:", str(error))
        return False

    status = get_value(result, "status")

    if status == "busy":
        return True

    if status == "locked":
        print("SEED MAKER STOP: RESEARCH LOCKED")
        return False

    if status == "missing_life_forms":
        print("SEED MAKER STOP: INPUT MISMATCH")
        return False

    if status == "output_full":
        print("SEED MAKER STOP: OUTPUT NOT EMPTY")
        return False

    if status not in ("seed_found", "sludge"):
        print("SEED MAKER STOP: UNKNOWN COMBINE STATUS:", status)
        return False

    saved = save_current_state(
        notebook,
        "running",
        result_status=status,
        seed_id=get_value(result, "seed_id"),
        species=get_value(result, "species"),
        accepted=True
    )

    if saved is None:
        return True

    if not machine.is_running():
        latest = notebook.get(ARCHIVE_KEY, None)
        return process_completed_trial(
            machine,
            notebook,
            latest.get("current", {})
        )

    return True


def process_current(machine, notebook, state):

    current = state.get("current")

    if not isinstance(current, dict):
        print("SEED MAKER STOP: INVALID CURRENT STATE")
        return False

    current_state = current.get("state")
    blend = current.get("blend", [])

    if (
        len(blend) != COMBINATION_SIZE
        or len(set(blend)) != COMBINATION_SIZE
    ):
        print("SEED MAKER STOP: INVALID SAVED BLEND")
        return False

    if current_state == "loading":
        return load_current_blend(
            machine,
            notebook,
            current
        )

    if current_state == "ready":
        return start_trial(
            machine,
            notebook,
            current
        )

    if current_state == "dispatching":

        if machine.is_running():
            return save_current_state(
                notebook,
                "running",
                accepted=input_is_empty(machine)
            ) is not None

        if input_matches_blend(machine, blend):
            return start_trial(
                machine,
                notebook,
                current
            )

        if not input_is_empty(machine):
            print("SEED MAKER STOP: PARTIAL INPUT DURING RECOVERY")
            return False

        return process_completed_trial(
            machine,
            notebook,
            current
        )

    if current_state == "running":

        if machine.is_running():

            if input_is_empty(machine) and not current.get("accepted", False):
                return save_current_state(
                    notebook,
                    "running",
                    accepted=True
                ) is not None

            return True

        if not input_is_empty(machine):
            print("SEED MAKER STOP: INPUT REMAINS AFTER TRIAL")
            return False

        current["accepted"] = True

        return process_completed_trial(
            machine,
            notebook,
            current
        )

    if current_state == "output_pending":
        return transfer_pending_seed(
            machine,
            notebook,
            current
        )

    print("SEED MAKER STOP: UNKNOWN CURRENT STATE:", current_state)
    return False


def initialize_state(machine, notebook):

    life_forms = machine.life_forms()

    if (
        not isinstance(life_forms, list)
        or len(life_forms) != 30
        or len(set(life_forms)) != 30
    ):
        print("SEED MAKER STOP: EXPECTED 30 UNIQUE LIFE FORMS")
        return None

    state = notebook.get(ARCHIVE_KEY, None)

    if state is None:

        def updater(current):
            return make_initial_state(life_forms)

        while True:

            result = notebook.transaction(
                ARCHIVE_KEY,
                make_initial_state(life_forms),
                updater
            )

            status = get_value(result, "status")

            if status == "busy":
                sleep(1)
                continue

            if status != "ok":
                return None

            break

        state = notebook.get(ARCHIVE_KEY, None)

    if (
        not isinstance(state, dict)
        or state.get("version") != STATE_VERSION
        or state.get("life_forms") is None
    ):
        print("SEED MAKER STOP: INVALID ARCHIVE STATE")
        return None

    saved_life_forms = state.get("life_forms")
    next_index = state.get("next_index")
    current = state.get("current")
    found = state.get("found")
    stats = state.get("stats")

    if (
        not isinstance(saved_life_forms, list)
        or len(saved_life_forms) != 30
        or len(set(saved_life_forms)) != 30
        or set(saved_life_forms) != set(life_forms)
    ):
        print("SEED MAKER STOP: LIFE FORM LIST CHANGED")
        return None

    if (
        not isinstance(next_index, int)
        or isinstance(next_index, bool)
        or next_index < 0
        or next_index > 4060
    ):
        print("SEED MAKER STOP: INVALID NEXT INDEX")
        return None

    if not isinstance(found, list) or not isinstance(stats, dict):
        print("SEED MAKER STOP: INVALID ARCHIVE DATA")
        return None

    for key in ("tested", "sludge", "seeds"):
        value = stats.get(key)

        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < 0
        ):
            print("SEED MAKER STOP: INVALID ARCHIVE STATISTICS")
            return None

    pending_seed = (
        isinstance(current, dict)
        and current.get("state") == "output_pending"
        and current.get("recorded", False)
    )

    expected_tested = next_index + (
        1 if pending_seed else 0
    )

    if (
        stats["tested"] != expected_tested
        or stats["tested"] != stats["sludge"] + stats["seeds"]
        or stats["seeds"] != len(found)
    ):
        print("SEED MAKER STOP: INCONSISTENT ARCHIVE STATISTICS")
        return None

    found_indices = []

    expected_blends = list(
        combinations(
            saved_life_forms,
            COMBINATION_SIZE
        )
    )

    for entry in found:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("index"), int)
            or isinstance(entry.get("index"), bool)
            or entry["index"] < 0
            or entry["index"] >= expected_tested
            or not isinstance(entry.get("seed_id"), str)
            or not isinstance(entry.get("blend"), list)
            or len(entry["blend"]) != COMBINATION_SIZE
            or len(set(entry["blend"])) != COMBINATION_SIZE
            or entry["blend"] != list(expected_blends[entry["index"]])
        ):
            print("SEED MAKER STOP: INVALID FOUND RECIPE")
            return None

        found_indices.append(entry["index"])

    if len(found_indices) != len(set(found_indices)):
        print("SEED MAKER STOP: DUPLICATE FOUND RECIPE INDEX")
        return None

    if current is not None:
        if (
            next_index >= 4060
            or not isinstance(current, dict)
            or current.get("index") != next_index
            or not isinstance(current.get("blend"), list)
            or len(current["blend"]) != COMBINATION_SIZE
            or len(set(current["blend"])) != COMBINATION_SIZE
            or current.get("state") not in (
                "loading",
                "ready",
                "dispatching",
                "running",
                "output_pending",
            )
        ):
            print("SEED MAKER STOP: INVALID CURRENT TRIAL")
            return None

        expected_blend = list(
            combinations(saved_life_forms, COMBINATION_SIZE)
        )[next_index]

        if current["blend"] != list(expected_blend):
            print("SEED MAKER STOP: CURRENT TRIAL MISMATCH")
            return None

    return state


def run():

    global SELF_LIFE_FORMS

    machine = self

    notebook = get_component("notebook")

    if notebook is None:
        print("SEED MAKER WAITING FOR DATA ARCHIVE")
        while notebook is None:
            sleep(10)
            notebook = get_component("notebook")

    SELF_LIFE_FORMS = machine.life_forms()

    state = initialize_state(
        machine,
        notebook
    )

    if state is None:
        return

    combinations_list = list(
        combinations(
            state["life_forms"],
            COMBINATION_SIZE
        )
    )

    total = len(combinations_list)

    if total != 4060:
        print("SEED MAKER STOP: INVALID COMBINATION COUNT")
        return

    print("SEED MAKER SEARCH START")
    print("LIFE FORMS:", len(state["life_forms"]))
    print("COMBINATIONS:", total)
    print("RESUMING AT:", state.get("next_index", 0))

    while True:

        try:

            state = notebook.get(
                ARCHIVE_KEY,
                None
            )

            if not isinstance(state, dict):
                print("SEED MAKER STOP: ARCHIVE READ FAILED")
                return

            next_index = state.get("next_index", 0)

            if next_index >= total:

                stats = state.get("stats", {})

                print("SEED MAKER SEARCH COMPLETE")
                print("TESTED:", stats.get("tested", 0))
                print("SLUDGE:", stats.get("sludge", 0))
                print("SEEDS:", stats.get("seeds", 0))
                print("FOUND RECIPES:", len(state.get("found", [])))
                return

            if state.get("current") is None:

                blend = list(combinations_list[next_index])

                def updater(current_state):

                    current_state["current"] = {
                        "index": next_index,
                        "blend": blend,
                        "state": "loading",
                        "recorded": False,
                    }

                    return current_state

                created = mutate_state(
                    notebook,
                    updater
                )

                if created is None:
                    sleep(WAIT_INTERVAL)
                    continue

                state = created

            if not process_current(
                machine,
                notebook,
                state
            ):
                return

        except Exception as error:

            print("SEED MAKER ERROR:", str(error))
            return

        sleep(WAIT_INTERVAL)


SELF_LIFE_FORMS = []
run()