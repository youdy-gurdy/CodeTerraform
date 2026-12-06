# ==========================================
# PRODUCTION MANAGER v1.3
#
# DESIGN:
# - Manage production for one configured factory.
# - Recover worker state and dispatch validated production tasks.
# ==========================================

from production.manager.inventory import (
    get_inventory,
    update_targets,
)

from production.manager.workers import (
    receive_messages,
    update_workers,
    is_worker_available,
    get_equipment,
)

from production.manager.dispatch import (
    select_task,
    select_manual_task,
    dispatch_task,
)

from production.manager.manual_orders import (
    process_manual_orders,
    remove_finished_orders,
    get_in_flight_quantity,
)

from production.manager.controller import (
    find_available_machine,
    process_results,
)

from production.manager.recipes import load_recipes


# Change this value for each Production Manager.
FACTORY_KEY = "outpost_6"


POLL_INTERVAL = 1
HEARTBEAT_TIMEOUT = 30

START_THRESHOLD = 0.70
STOP_THRESHOLD = 0.90

SMELTER_CAPACITY = 50

DESTINATION_RETRY_DELAY = 60

LOG_STATUS_INTERVAL = 10


notebook = get_component("notebook")

if notebook is None:
    raise RuntimeError("Data Archive unavailable")

factory_config = notebook.get("production.factories", {})

if not isinstance(factory_config, dict):
    raise RuntimeError("Invalid factory configuration")

factory = factory_config.get(FACTORY_KEY)

if not isinstance(factory, dict):
    raise RuntimeError(
        "Factory configuration not found: " + FACTORY_KEY
    )


OUTPOST_ID = factory.get("outpost_id")

if not isinstance(OUTPOST_ID, str) or not OUTPOST_ID:
    raise RuntimeError(
        "Invalid outpost ID for factory: " + FACTORY_KEY
    )

SMELTER_ITEMS = factory.get("smelter_items", [])
FABRICATOR_ITEMS = factory.get("fabricator_items", [])

if not isinstance(SMELTER_ITEMS, list):
    raise RuntimeError("Invalid smelter_items configuration")

if not isinstance(FABRICATOR_ITEMS, list):
    raise RuntimeError("Invalid fabricator_items configuration")

for item_id in SMELTER_ITEMS + FABRICATOR_ITEMS:
    if not isinstance(item_id, str) or not item_id:
        raise RuntimeError("Invalid production item configuration")


ACTIVE_PRODUCTION_ITEMS = (
    SMELTER_ITEMS + FABRICATOR_ITEMS
)


COMMAND_PREFIX = "production.command."
RESULT_CHANNEL = "production.result." + OUTPOST_ID
STATUS_CHANNEL = "production.status." + OUTPOST_ID
MANUAL_CHANNEL = "production.manual." + OUTPOST_ID


recipes = load_recipes()

SMELTER_RECIPES = recipes["smelter_recipes"]
FABRICATOR_RECIPES = recipes["fabricator_recipes"]
RECIPE_SOURCES = recipes["sources"]


comms = get_component("comms")
outpost = get_component(OUTPOST_ID)
clock = get_component("clock")

if comms is None:
    raise RuntimeError("Comms component unavailable")

if outpost is None:
    raise RuntimeError(
        "Outpost component unavailable: " + OUTPOST_ID
    )

if clock is None:
    raise RuntimeError("Clock component unavailable")


worker_status = {}

target_items = set()

active_requests = {}

destination_retry_after = {}

manual_queue = []

request_counter = 0
order_counter = 0
cycle = 0


print("=== PRODUCTION MANAGER v1.3 ===")
print("FACTORY:", FACTORY_KEY)
print("OUTPOST:", OUTPOST_ID)
print("SMELTER ITEMS:", len(SMELTER_ITEMS))
print("FABRICATOR ITEMS:", len(FABRICATOR_ITEMS))
print("STATUS CHANNEL:", STATUS_CHANNEL)
print("RESULT CHANNEL:", RESULT_CHANNEL)
print("MANUAL CHANNEL:", MANUAL_CHANNEL)

print(
    "SMELTER RECIPE SOURCE:",
    RECIPE_SOURCES["smelter"]["machine_id"],
    "OUTPOST:",
    RECIPE_SOURCES["smelter"]["outpost_id"],
    "RECIPES:",
    len(SMELTER_RECIPES)
)

print(
    "FABRICATOR RECIPE SOURCE:",
    RECIPE_SOURCES["fabricator"]["machine_id"],
    "OUTPOST:",
    RECIPE_SOURCES["fabricator"]["outpost_id"],
    "RECIPES:",
    len(FABRICATOR_RECIPES)
)


while True:

    cycle += 1

    try:

        update_workers(
            comms,
            STATUS_CHANNEL,
            worker_status,
            cycle,
            HEARTBEAT_TIMEOUT
        )

        process_results(
            comms,
            RESULT_CHANNEL,
            active_requests,
            worker_status,
            cycle,
            receive_messages,
            manual_queue
        )

        order_counter = process_manual_orders(
            comms,
            MANUAL_CHANNEL,
            manual_queue,
            active_requests,
            clock,
            order_counter,
            receive_messages
        )

        remove_finished_orders(
            manual_queue,
            active_requests
        )

        inventory = get_inventory(OUTPOST_ID)

        if inventory is not None:

            equipment = inventory.get(
                "equipment",
                []
            )

            update_targets(
                equipment,
                ACTIVE_PRODUCTION_ITEMS,
                target_items,
                START_THRESHOLD,
                STOP_THRESHOLD
            )

            machines = get_equipment(
                outpost,
                worker_status,
                get_component
            )

            dispatched_items = set()

            for request in active_requests.values():
                dispatched_items.add(request["item"])

            if manual_queue:

                order = manual_queue[0]

                if not order["cancelled"]:

                    manual_inventory = dict(inventory)

                    manual_inventory["material_totals"] = dict(
                        inventory.get("material_totals", {})
                    )

                    reserved_output = {}

                    for request in active_requests.values():

                        if request.get("order_id") == order["order_id"]:

                            item_id = request["item"]

                            reserved_output[item_id] = (
                                reserved_output.get(item_id, 0)
                                + request["expected_output"]
                            )

                    for machine in machines:

                        machine_id = machine["id"]
                        machine_type = machine["type"]

                        if machine_id in active_requests:
                            continue

                        available = find_available_machine(
                            machine_type,
                            [machine],
                            active_requests,
                            worker_status,
                            is_worker_available
                        )

                        if available is None:
                            continue

                        task_inventory = dict(manual_inventory)
                        task_inventory["smelter_recipes"] = SMELTER_RECIPES
                        task_inventory["fabricator_recipes"] = FABRICATOR_RECIPES

                        task = select_manual_task(
                            order,
                            task_inventory,
                            equipment,
                            machine,
                            worker_status,
                            SMELTER_CAPACITY,
                            active_requests,
                            reserved_output
                        )

                        if task is None:
                            continue

                        success, request_counter = dispatch_task(
                            task,
                            comms,
                            clock,
                            OUTPOST_ID,
                            COMMAND_PREFIX,
                            active_requests,
                            destination_retry_after,
                            cycle,
                            DESTINATION_RETRY_DELAY,
                            request_counter
                        )

                        if not success:
                            continue

                        quantity = (
                            task["recipe_data"]["output_count"]
                            * task["count"]
                        )

                        reserved_output[task["item"]] = (
                            reserved_output.get(task["item"], 0)
                            + quantity
                        )

                        for material, required in task["recipe_data"]["inputs"].items():

                            manual_inventory["material_totals"][material] = (
                                manual_inventory["material_totals"].get(material, 0)
                                - required * task["count"]
                            )

                        order["status"] = "in_progress"

                else:

                    order["status"] = "cancelling"

            else:

                for machine in machines:

                    machine_id = machine["id"]
                    machine_type = machine["type"]

                    if machine_id in active_requests:
                        continue

                    available = find_available_machine(
                        machine_type,
                        [machine],
                        active_requests,
                        worker_status,
                        is_worker_available
                    )

                    if available is None:
                        continue

                    task = select_task(
                        inventory,
                        equipment,
                        machine,
                        ACTIVE_PRODUCTION_ITEMS,
                        target_items,
                        dispatched_items,
                        destination_retry_after,
                        worker_status,
                        SMELTER_RECIPES,
                        FABRICATOR_RECIPES,
                        cycle,
                        SMELTER_CAPACITY,
                        START_THRESHOLD,
                        STOP_THRESHOLD
                    )

                    if task is None:
                        continue

                    success, request_counter = dispatch_task(
                        task,
                        comms,
                        clock,
                        OUTPOST_ID,
                        COMMAND_PREFIX,
                        active_requests,
                        destination_retry_after,
                        cycle,
                        DESTINATION_RETRY_DELAY,
                        request_counter
                    )

                    if success:
                        dispatched_items.add(task["item"])

        if cycle % LOG_STATUS_INTERVAL == 0:

            print(
                "MANAGER STATUS:",
                "FACTORY =", FACTORY_KEY,
                "WORKERS =", len(worker_status),
                "TARGETS =", len(target_items),
                "ACTIVE =", len(active_requests),
                "MANUAL QUEUE =", len(manual_queue)
            )

            for order in manual_queue:

                print(
                    "MANUAL ORDER:",
                    order["order_id"],
                    "ITEM =", order["item"],
                    "STATUS =", order["status"],
                    "DELIVERED =", order["delivered_quantity"],
                    "IN FLIGHT =", get_in_flight_quantity(
                        order["order_id"],
                        active_requests
                    ),
                    "PLANNED =", order["planned_quantity"]
                )

            for item_id in target_items:
                print("PRODUCTION TARGET:", item_id)

            for machine_id in active_requests:

                request = active_requests[machine_id]

                print(
                    "ACTIVE MACHINE:",
                    machine_id,
                    "ITEM:",
                    request["item"],
                    "DESTINATION:",
                    request.get("destination_equipment"),
                    "MANUAL ORDER:",
                    request.get("order_id")
                )

        sleep(POLL_INTERVAL)

    except Exception as error:

        print(
            "MANAGER ERROR:",
            str(error)
        )

        sleep(2)
