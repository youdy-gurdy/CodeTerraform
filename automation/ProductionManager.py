# ==========================================
# PRODUCTION MANAGER v2.0
#
# DESIGN:
# - Manage production for one configured factory.
# - Evaluate every available machine each cycle.
# - Support Smelter, Fabricator, and Fuel Assembler.
# - Keep worker monitoring independent from task selection.
# - Fall back to automatic production when a manual order
#   cannot currently be produced.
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
FACTORY_KEY = "outpost_18"


POLL_INTERVAL = 1
HEARTBEAT_TIMEOUT = 30

START_THRESHOLD = 0.70
STOP_THRESHOLD = 0.90

STOCK_START_THRESHOLD = 0.1
STOCK_STOP_THRESHOLD = 0.2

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
FABRICATOR_CONFIG = factory.get("fabricator_items")
FUEL_ASSEMBLER_ITEMS = factory.get("fuel_assembler_items", [])

if not isinstance(SMELTER_ITEMS, list):
    raise RuntimeError("Invalid smelter_items configuration")

if not isinstance(FABRICATOR_CONFIG, dict):
    raise RuntimeError(
        "fabricator_items must use the bulk/stock/on_demand format"
    )

required_fabricator_groups = {
    "bulk",
    "stock",
    "on_demand",
}

if set(FABRICATOR_CONFIG.keys()) != required_fabricator_groups:
    raise RuntimeError(
        "fabricator_items must contain exactly: bulk, stock, on_demand"
    )

FABRICATOR_BULK_ITEMS = FABRICATOR_CONFIG["bulk"]
FABRICATOR_STOCK_ITEMS = FABRICATOR_CONFIG["stock"]
FABRICATOR_ON_DEMAND_ITEMS = FABRICATOR_CONFIG["on_demand"]

for group_name, items in (
    ("smelter_items", SMELTER_ITEMS),
    ("fabricator_items.bulk", FABRICATOR_BULK_ITEMS),
    ("fabricator_items.stock", FABRICATOR_STOCK_ITEMS),
    ("fabricator_items.on_demand", FABRICATOR_ON_DEMAND_ITEMS),
    ("fuel_assembler_items", FUEL_ASSEMBLER_ITEMS),
):

    if not isinstance(items, list):
        raise RuntimeError(
            "Invalid production item list: " + group_name
        )

    for item_id in items:

        if not isinstance(item_id, str) or not item_id:
            raise RuntimeError(
                "Invalid production item in " + group_name
            )

fabricator_item_groups = (
    FABRICATOR_BULK_ITEMS
    + FABRICATOR_STOCK_ITEMS
    + FABRICATOR_ON_DEMAND_ITEMS
)

if len(fabricator_item_groups) != len(set(fabricator_item_groups)):
    raise RuntimeError(
        "Fabricator items must not appear in multiple groups"
    )

if len(FUEL_ASSEMBLER_ITEMS) != len(set(FUEL_ASSEMBLER_ITEMS)):
    raise RuntimeError(
        "Fuel Assembler items must not contain duplicates"
    )

for item_id in FUEL_ASSEMBLER_ITEMS:

    if item_id not in ("fuel_rod", "nuclear_battery"):
        raise RuntimeError(
            "Unsupported Fuel Assembler item: " + item_id
        )


ACTIVE_PRODUCTION_ITEMS = (
    SMELTER_ITEMS
    + FABRICATOR_BULK_ITEMS
    + FABRICATOR_STOCK_ITEMS
    + FUEL_ASSEMBLER_ITEMS
)


COMMAND_PREFIX = "production.command."
RESULT_CHANNEL = "production.result." + OUTPOST_ID
STATUS_CHANNEL = "production.status." + OUTPOST_ID
MANUAL_CHANNEL = "production.manual." + OUTPOST_ID


recipes = load_recipes(OUTPOST_ID)

SMELTER_RECIPES = recipes["smelter_recipes"]
FABRICATOR_RECIPES = recipes["fabricator_recipes"]
FUEL_ASSEMBLER_RECIPES = recipes["fuel_assembler_recipes"]
RECIPE_SOURCES = recipes["sources"]

if FUEL_ASSEMBLER_ITEMS and not FUEL_ASSEMBLER_RECIPES:
    raise RuntimeError(
        "Fuel Assembler items configured but no Fuel Assembler recipes found"
    )

for item_id in FUEL_ASSEMBLER_ITEMS:

    if item_id not in FUEL_ASSEMBLER_RECIPES:
        raise RuntimeError(
            "Fuel Assembler recipe unavailable: " + item_id
        )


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


def is_machine_available(machine):

    return (
        find_available_machine(
            machine["type"],
            [machine],
            active_requests,
            worker_status,
            is_worker_available
        )
        is not None
    )


print("=== PRODUCTION MANAGER v2.0 ===")
print("FACTORY:", FACTORY_KEY)
print("OUTPOST:", OUTPOST_ID)
print("SMELTER ITEMS:", len(SMELTER_ITEMS))
print("FABRICATOR BULK ITEMS:", len(FABRICATOR_BULK_ITEMS))
print("FABRICATOR STOCK ITEMS:", len(FABRICATOR_STOCK_ITEMS))
print("FABRICATOR ON-DEMAND ITEMS:", len(FABRICATOR_ON_DEMAND_ITEMS))
print("FUEL ASSEMBLER ITEMS:", FUEL_ASSEMBLER_ITEMS)
print("STOCK THRESHOLDS:", STOCK_START_THRESHOLD, STOCK_STOP_THRESHOLD)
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

if RECIPE_SOURCES["fuel_assembler"] is not None:

    print(
        "FUEL ASSEMBLER RECIPE SOURCE:",
        RECIPE_SOURCES["fuel_assembler"]["machine_id"],
        "OUTPOST:",
        RECIPE_SOURCES["fuel_assembler"]["outpost_id"],
        "RECIPES:",
        len(FUEL_ASSEMBLER_RECIPES)
    )


while True:

    cycle += 1

    try:

        # ----------------------------------
        # 1. Worker monitoring
        # ----------------------------------

        update_workers(
            comms,
            STATUS_CHANNEL,
            worker_status,
            cycle,
            HEARTBEAT_TIMEOUT
        )

        # ----------------------------------
        # 2. Process production results
        # ----------------------------------

        process_results(
            comms,
            RESULT_CHANNEL,
            active_requests,
            worker_status,
            cycle,
            receive_messages,
            manual_queue
        )

        # ----------------------------------
        # 3. Process manual orders
        # ----------------------------------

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

        # ----------------------------------
        # 4. Read inventory and update targets
        # ----------------------------------

        inventory = get_inventory(OUTPOST_ID)

        if inventory is not None:

            equipment = inventory["equipment"]

            # Storage data is valid only for this inventory snapshot.
            storage_cache = {}

            update_targets(
                equipment,
                ACTIVE_PRODUCTION_ITEMS,
                target_items,
                START_THRESHOLD,
                STOP_THRESHOLD,
                FABRICATOR_STOCK_ITEMS,
                STOCK_START_THRESHOLD,
                STOCK_STOP_THRESHOLD,
                storage_cache
            )

            # ----------------------------------
            # 5. Discover machines
            # ----------------------------------

            machines = get_equipment(
                outpost,
                worker_status,
                get_component
            )

            # ----------------------------------
            # 6. Prepare output reservations
            # ----------------------------------

            reserved_output = {}

            for request in active_requests.values():

                item_id = request["item"]

                reserved_output[item_id] = (
                    reserved_output.get(item_id, 0)
                    + request.get("expected_output", 0)
                )

            # Share one material snapshot across all dispatches.
            dispatch_inventory = dict(inventory)

            dispatch_inventory["material_totals"] = dict(
                inventory.get("material_totals", {})
            )

            dispatch_inventory["smelter_recipes"] = SMELTER_RECIPES
            dispatch_inventory["fabricator_recipes"] = FABRICATOR_RECIPES
            dispatch_inventory["fuel_assembler_recipes"] = (
                FUEL_ASSEMBLER_RECIPES
            )

            # Reserve inputs for requests not yet accepted.
            for request in active_requests.values():

                if request.get("accepted"):
                    continue

                for material, quantity in request.get(
                    "reserved_inputs",
                    {}
                ).items():

                    dispatch_inventory["material_totals"][material] = (
                        dispatch_inventory["material_totals"].get(material, 0)
                        - quantity
                    )

            # ----------------------------------
            # 7. Evaluate every available machine
            # ----------------------------------

            for machine in machines:

                machine_id = machine["id"]
                machine_type = machine["type"]

                if not is_machine_available(machine):
                    continue

                # ----------------------------------
                # Manual orders have priority.
                # Fall back to automatic production
                # when the manual order cannot run.
                # ----------------------------------

                if manual_queue:

                    order = manual_queue[0]

                    if order["cancelled"]:

                        order["status"] = "cancelling"

                    else:

                        manual_reserved_output = {}

                        for request in active_requests.values():

                            if request.get("order_id") != order["order_id"]:
                                continue

                            item_id = request["item"]

                            manual_reserved_output[item_id] = (
                                manual_reserved_output.get(item_id, 0)
                                + request["expected_output"]
                            )

                        task = select_manual_task(
                            order,
                            dispatch_inventory,
                            equipment,
                            machine,
                            worker_status,
                            SMELTER_CAPACITY,
                            active_requests,
                            manual_reserved_output,
                            storage_cache
                        )

                        if task is not None:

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
                                request_counter,
                                inventory["snapshot"]
                            )

                            if success:

                                for material, required in task[
                                    "recipe_data"
                                ]["inputs"].items():

                                    dispatch_inventory["material_totals"][
                                        material
                                    ] = (
                                        dispatch_inventory[
                                            "material_totals"
                                        ].get(material, 0)
                                        - required * task["count"]
                                    )

                                item_id = task["item"]

                                reserved_output[item_id] = (
                                    reserved_output.get(item_id, 0)
                                    + task["count"]
                                    * task["recipe_data"]["output_count"]
                                )

                                order["status"] = "in_progress"
                                continue

                # ----------------------------------
                # Automatic production
                # ----------------------------------

                if machine_type == "fuel_assembler":

                    machine_active_items = FUEL_ASSEMBLER_ITEMS

                else:

                    machine_active_items = (
                        SMELTER_ITEMS
                        + FABRICATOR_BULK_ITEMS
                    )

                task = select_task(
                    dispatch_inventory,
                    equipment,
                    machine,
                    machine_active_items,
                    target_items,
                    reserved_output,
                    destination_retry_after,
                    worker_status,
                    SMELTER_RECIPES,
                    FABRICATOR_RECIPES,
                    cycle,
                    SMELTER_CAPACITY,
                    START_THRESHOLD,
                    STOP_THRESHOLD,
                    storage_cache,
                    FUEL_ASSEMBLER_RECIPES
                )

                # Fabricator stock uses separate thresholds.
                if machine_type == "fabricator":

                    stock_task = select_task(
                        dispatch_inventory,
                        equipment,
                        machine,
                        FABRICATOR_STOCK_ITEMS,
                        target_items,
                        reserved_output,
                        destination_retry_after,
                        worker_status,
                        SMELTER_RECIPES,
                        FABRICATOR_RECIPES,
                        cycle,
                        SMELTER_CAPACITY,
                        STOCK_START_THRESHOLD,
                        STOCK_STOP_THRESHOLD,
                        storage_cache,
                        FUEL_ASSEMBLER_RECIPES
                    )

                    if stock_task is not None and (
                        task is None
                        or stock_task["fill"] < task["fill"]
                    ):
                        task = stock_task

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
                    request_counter,
                    inventory["snapshot"]
                )

                if not success:
                    continue

                for material, required in task[
                    "recipe_data"
                ]["inputs"].items():

                    dispatch_inventory["material_totals"][material] = (
                        dispatch_inventory["material_totals"].get(material, 0)
                        - required * task["count"]
                    )

                item_id = task["item"]

                reserved_output[item_id] = (
                    reserved_output.get(item_id, 0)
                    + task["count"]
                    * task["recipe_data"]["output_count"]
                )

        # ----------------------------------
        # 8. Status logging
        # ----------------------------------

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

            for machine_id, request in active_requests.items():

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