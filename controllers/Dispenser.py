# ==========================================
# DISPENSER CONTROLLER v1.1
#
# DESIGN:
# - Detect the outpost containing this Dispenser.
# - Find Warehouses in the same outpost.
# - Refill the Dispenser input using Storage Manager.
# - Keep the Dispenser enabled.
# - Retry when salt is unavailable.
# ==========================================

from storage.core.query import get_outposts_snapshot
from storage.logistics.transfer import execute_transfer


# ==========================================
# CONFIGURATION
# ==========================================

ITEM_ID = "salt"

POLL_INTERVAL = 5


# ==========================================
# OUTPOST DETECTION
# ==========================================

def get_home_outpost_id():

    network = get_component("outpost_network")

    if network is None:
        return None

    for outpost in network.outposts():

        for machine in outpost.harvesting_machines():

            if machine.id == self.id:
                return outpost.id

    return None


# ==========================================
# STORAGE
# ==========================================

def get_storage_snapshot(outpost_id):

    try:

        snapshot = get_outposts_snapshot([outpost_id])

    except Exception as error:

        print("STORAGE SNAPSHOT FAILED:", error)
        return None

    if not snapshot.get("success", False):

        print("STORAGE SNAPSHOT UNSUCCESSFUL")
        return None

    if snapshot.get("errors"):

        print("STORAGE SNAPSHOT ERRORS:", snapshot["errors"])
        return None

    return snapshot


def get_warehouses(snapshot, outpost_id):

    warehouses = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != outpost_id:
            continue

        if equipment.get("type") != "warehouse":
            continue

        warehouses.append({
            "id": equipment["id"],
            "stacks": equipment.get("stacks", []),
        })

    return warehouses


def get_warehouse_salt(warehouse):

    total = 0

    for stack in warehouse.get("stacks", []):

        if (
            stack.get("item_id") == ITEM_ID
            and stack.get("properties") is None
        ):

            total += stack.get("count", 0)

    return total


# ==========================================
# REFILL
# ==========================================

def refill_dispenser(outpost_id):

    current = self.input.count()
    capacity = self.input.capacity()

    available_space = capacity - current

    if available_space <= 0:
        return True

    snapshot = get_storage_snapshot(outpost_id)

    if snapshot is None:
        return False

    warehouses = get_warehouses(
        snapshot,
        outpost_id
    )

    if not warehouses:

        print("NO WAREHOUSE FOUND")
        return False

    remaining = available_space

    for warehouse in warehouses:

        if remaining <= 0:
            break

        available = get_warehouse_salt(warehouse)

        if available <= 0:
            continue

        quantity = min(
            available,
            remaining
        )

        result = execute_transfer(
            warehouse["id"],
            self.id,
            ITEM_ID,
            quantity,
            local_input_slot=self.input
        )

        if not result.get("success", False):

            print(
                "SALT TRANSFER FAILED:",
                warehouse["id"],
                result.get("status"),
                result.get("message")
            )

            continue

        moved = result.get("moved", 0)

        if moved > 0:

            remaining -= moved

            print(
                "SALT TRANSFERRED:",
                moved,
                "FROM:",
                warehouse["id"]
            )

    current = self.input.count()

    print(
        "DISPENSER INPUT:",
        current,
        "/",
        capacity
    )

    return remaining == 0


# ==========================================
# MAIN
# ==========================================

print("==========================================")
print("DISPENSER CONTROLLER v1.1")
print("==========================================")

outpost_id = get_home_outpost_id()

if outpost_id is None:

    print("DISPENSER OUTPOST NOT FOUND")

else:

    print("OUTPOST:", outpost_id)

    while True:

        if not self.is_enabled():

            result = self.set_enabled(True)

            if result.status != "ok":

                print(
                    "DISPENSER ENABLE FAILED:",
                    result.status,
                    result.message
                )

                sleep(POLL_INTERVAL)
                continue

            print("DISPENSER ENABLED")

        if self.input.count() < self.input.capacity():

            refill_dispenser(outpost_id)

        sleep(POLL_INTERVAL)
