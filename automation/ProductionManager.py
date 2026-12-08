# ==========================================
# PRODUCTION MANAGER v1.5
#
# DESIGN:
# - Manage production for one configured factory.
# - Select tasks only when a machine becomes available
#   or relevant inventory/order state changes.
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
FACTORY_KEY = "outpost_6"


POLL_INTERVAL = 1
HEARTBEAT_TIMEOUT = 30

START_THRESHOLD = 0.70
STOP_THRESHOLD = 0.90

STOCK_START_THRESHOLD = 0.025
STOCK_STOP_THRESHOLD = 0.05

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

ACTIVE_PRODUCTION_ITEMS = (
    SMELTER_ITEMS
    + FABRICATOR_BULK_ITEMS
    + FABRICATOR_STOCK_ITEMS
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

pending_machine_ids = set()
previous_machine_availability = {}

last_inventory_signature = None
last_manual_signature = None

request_counter = 0
order_counter = 0
cycle = 0


def get_inventory_signature(inventory):

    material_totals = inventory.get(
        "material_totals",
        {}
    )

    equipment = inventory.get(
        "equipment",
        []
    )

    materials = tuple(
        sorted(
            [
                (str(item_id), count)
                for item_id, count in material_totals.items()
            ],
            key=lambda entry: entry[0]
        )
    )

    equipment_state = []

    for entry in equipment:

        equipment_id = entry.get("id")

        for stack in entry.get("stacks", []):

            equipment_state.append((
                str(equipment_id),
                str(stack.get("item_id")),
                stack.get("count", 0),
                stack.get("capacity", 0),
            ))

    equipment_state.sort(
        key=lambda entry: (
            entry[0],
            entry[1]
        )
    )

    return (
        materials,
        tuple(equipment_state)
    )


def get_manual_signature(manual_queue):

    signature = []

    for order in manual_queue:

        signature.append((
            order.get("order_id"),
            order.get("item"),
            order.get("cancelled"),
            order.get("status"),
            order.get("planned_quantity"),
            order.get("delivered_quantity"),
        ))

    return tuple(signature)


def is_machine_available(machine):

    machine_type = machine["type"]

    return (
        find_available_machine(
            machine_type,
            [machine],
            active_requests,
            worker_status,
            is_worker_available
        )
        is not None
    )


print("=== PRODUCTION MANAGER v1.6 ===")
print("FACTORY:", FACTORY_KEY)
print("OUTPOST:", OUTPOST_ID)
print("SMELTER ITEMS:", len(SMELTER_ITEMS))
print("FABRICATOR BULK ITEMS:", len(FABRICATOR_BULK_ITEMS))
print("FABRICATOR STOCK ITEMS:", len(FABRICATOR_STOCK_ITEMS))
print("FABRICATOR ON-DEMAND ITEMS:", len(FABRICATOR_ON_DEMAND_ITEMS))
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

        manual_signature = get_manual_signature(
            manual_queue
        )

        manual_changed = (
            manual_signature != last_manual_signature
        )

        last_manual_signature = manual_signature

        # ----------------------------------
        # 4. Read inventory
        # ----------------------------------

        inventory = get_inventory(OUTPOST_ID)

        if inventory is not None:

            equipment = inventory.get(
                "equipment",
                []
            )

            inventory_signature = get_inventory_signature(
                inventory
            )

            inventory_changed = (
                inventory_signature != last_inventory_signature
            )

            last_inventory_signature = inventory_signature

            # ----------------------------------
            # 5. Update production targets
            # ----------------------------------

            update_targets(
                equipment,
                ACTIVE_PRODUCTION_ITEMS,
                target_items,
                START_THRESHOLD,
                STOP_THRESHOLD,
                FABRICATOR_STOCK_ITEMS,
                STOCK_START_THRESHOLD,
                STOCK_STOP_THRESHOLD
            )

            # ----------------------------------
            # 6. Discover available machines
            # ----------------------------------

            machines = get_equipment(
                outpost,
                worker_status,
                get_component
            )

            available_machine_ids = set()

            for machine in machines:

                machine_id = machine["id"]

                available = is_machine_available(
                    machine
                )

                available_machine_ids.add(machine_id)

                was_available = previous_machine_availability.get(
                    machine_id,
                    False
                )

                # A newly available machine needs a task decision.
                if available and not was_available:
                    pending_machine_ids.add(machine_id)

                previous_machine_availability[machine_id] = (
                    available
                )

            # Remove machines that are no longer managed.
            for machine_id in list(previous_machine_availability.keys()):

                if machine_id not in available_machine_ids:

                    del previous_machine_availability[machine_id]
                    pending_machine_ids.discard(machine_id)

            # Inventory changes can make previously impossible
            # production tasks possible.
            if inventory_changed:

                for machine in machines:

                    if is_machine_available(machine):
                        pending_machine_ids.add(
                            machine["id"]
                        )

            # Manual order changes require reevaluation.
            if manual_changed:

                for machine in machines:

                    if is_machine_available(machine):
                        pending_machine_ids.add(
                            machine["id"]
                        )

            # Retry destination failures after their cooldown.
            cooldown_ready = False

            for retry_cycle in destination_retry_after.values():

                if cycle >= retry_cycle:
                    cooldown_ready = True
                    break

            if cooldown_ready:

                for machine in machines:

                    if is_machine_available(machine):
                        pending_machine_ids.add(
                            machine["id"]
                        )

            # ----------------------------------
            # 7. Prepare dispatched item list
            # ----------------------------------

            dispatched_items = set()

            for request in active_requests.values():
                dispatched_items.add(request["item"])

            # ----------------------------------
            # 8. Select tasks only for pending
            #    available machines
            # ----------------------------------

            # Share one material snapshot across all dispatches this cycle.
            dispatch_inventory = dict(inventory)

            dispatch_inventory["material_totals"] = dict(
                inventory.get("material_totals", {})
            )

            dispatch_inventory["smelter_recipes"] = SMELTER_RECIPES
            dispatch_inventory["fabricator_recipes"] = FABRICATOR_RECIPES

            # Reserve materials for requests not yet accepted by workers.
            for request in active_requests.values():

                if request.get("accepted"):
                    continue

                for material, quantity in request.get("reserved_inputs", {}).items():

                    dispatch_inventory["material_totals"][material] = (
                        dispatch_inventory["material_totals"].get(material, 0)
                        - quantity
                    )

            for machine in machines:

                machine_id = machine["id"]
                machine_type = machine["type"]

                if machine_id not in pending_machine_ids:
                    continue

                if not is_machine_available(machine):
                    pending_machine_ids.discard(machine_id)
                    continue

                # ----------------------------------
                # Manual orders have priority.
                # If the manual order cannot currently
                # be produced, fall through to automatic
                # production instead of idling the machine.
                # ----------------------------------

                manual_task_dispatched = False

                if manual_queue:

                    order = manual_queue[0]

                    if order["cancelled"]:

                        order["status"] = "cancelling"

                    else:

                        reserved_output = {}

                        for request in active_requests.values():

                            if request.get("order_id") == order["order_id"]:

                                item_id = request["item"]

                                reserved_output[item_id] = (
                                    reserved_output.get(item_id, 0)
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
                            reserved_output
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
                                request_counter
                            )

                            if success:

                                for material, required in task["recipe_data"]["inputs"].items():

                                    dispatch_inventory["material_totals"][material] = (
                                        dispatch_inventory["material_totals"].get(material, 0)
                                        - required * task["count"]
                                    )

                                order["status"] = "in_progress"

                                pending_machine_ids.discard(machine_id)

                                manual_task_dispatched = True

                if manual_task_dispatched:
                    continue

                # ----------------------------------
                # Automatic production
                # ----------------------------------

                # Bulk production keeps the existing 70% / 90% policy.
                task = select_task(
                    dispatch_inventory,
                    equipment,
                    machine,
                    SMELTER_ITEMS + FABRICATOR_BULK_ITEMS,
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

                # Fabricator stock uses a separate 5% / 15% hysteresis.
                if machine_type == "fabricator":

                    stock_task = select_task(
                        dispatch_inventory,
                        equipment,
                        machine,
                        FABRICATOR_STOCK_ITEMS,
                        target_items,
                        dispatched_items,
                        destination_retry_after,
                        worker_status,
                        SMELTER_RECIPES,
                        FABRICATOR_RECIPES,
                        cycle,
                        SMELTER_CAPACITY,
                        STOCK_START_THRESHOLD,
                        STOCK_STOP_THRESHOLD
                    )

                    if stock_task is not None and (
                        task is None
                        or stock_task["fill"] < task["fill"]
                    ):
                        task = stock_task

                if task is None:

                    pending_machine_ids.discard(machine_id)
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

                pending_machine_ids.discard(machine_id)

                if success:

                    for material, required in task["recipe_data"]["inputs"].items():

                        dispatch_inventory["material_totals"][material] = (
                            dispatch_inventory["material_totals"].get(material, 0)
                            - required * task["count"]
                        )

                    dispatched_items.add(task["item"])

        # ----------------------------------
        # 9. Status logging
        # ----------------------------------

        if cycle % LOG_STATUS_INTERVAL == 0:

            print(
                "MANAGER STATUS:",
                "FACTORY =", FACTORY_KEY,
                "WORKERS =", len(worker_status),
                "TARGETS =", len(target_items),
                "ACTIVE =", len(active_requests),
                "PENDING MACHINES =", len(pending_machine_ids),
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
