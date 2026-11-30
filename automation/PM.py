# ==========================================
# PRODUCTION MANAGER v1.0
#
# DESIGN:
# - Coordinate production across smelters and fabricators.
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
    dispatch_task,
)

from production.manager.controller import (
    find_available_machine,
    process_results,
)


# ==========================================
# SETTINGS
# ==========================================

OUTPOST_ID = "outpost_1"

COMMAND_PREFIX = "production.command."
RESULT_CHANNEL = "production.result"
STATUS_CHANNEL = "production.status"

POLL_INTERVAL = 1
HEARTBEAT_TIMEOUT = 30

START_THRESHOLD = 0.70
STOP_THRESHOLD = 0.90

SMELTER_CAPACITY = 50

DESTINATION_RETRY_DELAY = 60

LOG_STATUS_INTERVAL = 10


# ==========================================
# PRODUCTION ITEMS
# ==========================================

SMELTER_ITEMS = [
    "iron_ingot",
    "titanium_ingot",
    "glass",
]

FABRICATOR_ITEMS = [
    "gas_pipe_segment",
    "liquid_pipe_segment",
    "power_line_segment",
]

ACTIVE_PRODUCTION_ITEMS = (
    SMELTER_ITEMS + FABRICATOR_ITEMS
)


# ==========================================
# COMPONENTS
# ==========================================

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


# ==========================================
# RECIPE DATABASE
# ==========================================

notebook = get_component("notebook")

if notebook is None:
    raise RuntimeError("Data Archive unavailable")

RECIPE_DATABASE = notebook.get(
    "production.recipes",
    {}
)

if not isinstance(RECIPE_DATABASE, dict):
    raise RuntimeError("Invalid recipe database")

SMELTER_RECIPES = RECIPE_DATABASE.get(
    "smelter",
    {}
)

FABRICATOR_RECIPES = RECIPE_DATABASE.get(
    "fabricator",
    {}
)

if not isinstance(SMELTER_RECIPES, dict):
    raise RuntimeError("Invalid smelter recipes")

if not isinstance(FABRICATOR_RECIPES, dict):
    raise RuntimeError("Invalid fabricator recipes")

print(
    "RECIPE DATABASE LOADED:",
    "SMELTER =", len(SMELTER_RECIPES),
    "FABRICATOR =", len(FABRICATOR_RECIPES)
)


# ==========================================
# STATE
# ==========================================

worker_status = {}

target_items = set()

active_requests = {}

destination_retry_after = {}

bootstrap_dispatched = set()

request_counter = 0
cycle = 0


# ==========================================
# STARTUP
# ==========================================

print("=== PRODUCTION MANAGER v1.0 ===")
print("OUTPOST:", OUTPOST_ID)
print("SMELTER: ENABLED")
print("FABRICATOR: ENABLED")
print("RECIPE SOURCE: DATA ARCHIVE")
print("RECIPE KEY: production.recipes")
print("FABRICATOR BYPRODUCT DELIVERY: WORKER MANAGED")
print("BOOTSTRAP PRODUCTION: ONE BATCH")
print("WORKER RECOVERY: ORPHAN AUTO-RECOVERY")
print("ORPHAN WORKERS: DISPATCH BLOCKED")
print("RESERVATION SYSTEM: DISABLED")
print("OUTPUT DESTINATION PREFLIGHT: ENABLED")
print("COMPLETION: IMMEDIATE WORKER CACHE RELEASE")
print("INVENTORY SOURCE: QUERY API v1.5")
print("INVENTORY SCOPE:", OUTPOST_ID)


# ==========================================
# MAIN
# ==========================================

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
            receive_messages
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
                bootstrap_dispatched,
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
                    bootstrap_dispatched,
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
                    bootstrap_dispatched,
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
                "WORKERS =", len(worker_status),
                "TARGETS =", len(target_items),
                "ACTIVE =", len(active_requests),
                "BOOTSTRAP =", len(bootstrap_dispatched)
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
                    request.get("destination_equipment")
                )

        sleep(POLL_INTERVAL)

    except Exception as error:

        print(
            "MANAGER ERROR:",
            str(error)
        )

        sleep(2)
