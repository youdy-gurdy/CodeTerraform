# ==========================================
# LIGHTNING ROD CONTROLLER v1.0
#
# DESIGN:
# - Monitor lightning rod energy and integrity.
# - Keep all stored energy as emergency reserve.
# - Allow battery power to be used before lightning rod energy.
# - Automatically repair when integrity is below 0.9.
# - Use Storage Manager for storm glass supply.
# - Support normal and large warehouses.
# ==========================================

from storage.core.query import get_outposts_snapshot
from storage.logistics.transfer import execute_transfer


# ==========================================
# CONFIGURATION
# ==========================================

# Repair when integrity falls below this value.
REPAIR_THRESHOLD = 0.9

REPAIR_ITEM_ID = "storm_glass"
REPAIR_QUANTITY = 1

POLL_INTERVAL = 30

# Print energy information every 10 cycles.
# 10 cycles = 5 minutes with the default interval.
REPORT_INTERVAL_CYCLES = 10


# ==========================================
# STATUS
# ==========================================

def set_rod_status(message, level="info"):

    try:
        self.set_status(message, level)
    except Exception:
        pass


# ==========================================
# INPUT
# ==========================================

def get_input_count(item_id):

    total = 0

    for stack in self.input.stacks():

        if (
            stack.id == item_id
            and stack.count > 0
            and stack.properties is None
        ):
            total += stack.count

    return total


# ==========================================
# WAREHOUSE DISCOVERY
# ==========================================

def get_local_warehouses(snapshot):

    warehouses = []

    outpost_id = self.outpost.id

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != outpost_id:
            continue

        # Both warehouse and large_warehouse
        # are normalized to "warehouse".
        if equipment.get("type") != "warehouse":
            continue

        warehouses.append({
            "id": equipment.get("id"),
            "stacks": equipment.get("stacks", []),
        })

    return warehouses


def get_warehouse_stock(warehouse, item_id):

    total = 0

    for stack in warehouse.get("stacks", []):

        if stack.get("item_id") != item_id:
            continue

        if stack.get("properties") is not None:
            continue

        total += stack.get("count", 0)

    return total


# ==========================================
# MATERIAL SUPPLY
# ==========================================

def supply_repair_material():

    current = get_input_count(REPAIR_ITEM_ID)

    if current >= REPAIR_QUANTITY:
        return True

    required = REPAIR_QUANTITY - current

    try:

        snapshot = get_outposts_snapshot([
            self.outpost.id
        ])

    except Exception as error:

        print(
            "LIGHTNING ROD SNAPSHOT ERROR:",
            str(error)
        )

        return False

    # The target outpost must have been scanned.
    # Do not reject the snapshot only because another
    # piece of equipment caused a scan error.
    if self.outpost.id not in snapshot.get(
        "scanned_outposts",
        []
    ):

        print(
            "LIGHTNING ROD OUTPOST NOT SCANNED:",
            snapshot.get("errors", [])
        )

        return False

    # Other equipment scan errors are warnings.
    # Successfully scanned local warehouses remain usable.
    if snapshot.get("errors"):

        print(
            "LIGHTNING ROD SNAPSHOT WARNINGS:",
            snapshot.get("errors")
        )

    warehouses = get_local_warehouses(snapshot)

    if not warehouses:

        print("LIGHTNING ROD NO LOCAL WAREHOUSE")
        return False

    for warehouse in warehouses:

        if required <= 0:
            break

        warehouse_id = warehouse.get("id")

        if not warehouse_id:
            continue

        available = get_warehouse_stock(
            warehouse,
            REPAIR_ITEM_ID
        )

        if available <= 0:
            continue

        quantity = min(
            available,
            required
        )

        result = execute_transfer(
            source_id=warehouse_id,
            destination_id=self.id,
            item_id=REPAIR_ITEM_ID,
            quantity=quantity,
            properties=None,
            local_input_slot=self.input
        )

        if not result.get("success", False):

            print(
                "LIGHTNING ROD MATERIAL TRANSFER FAILED:",
                warehouse_id,
                result.get("status"),
                result.get("message")
            )

            continue

        moved = result.get("moved", 0)

        if (
            not isinstance(moved, int)
            or isinstance(moved, bool)
            or moved <= 0
        ):
            continue

        required -= moved

        print(
            "LIGHTNING ROD MATERIAL TRANSFERRED:",
            moved,
            "FROM:",
            warehouse_id
        )

    return get_input_count(REPAIR_ITEM_ID) >= REPAIR_QUANTITY


# ==========================================
# REPAIR
# ==========================================

def repair_if_needed():

    integrity = self.integrity()

    if integrity >= REPAIR_THRESHOLD:
        return True

    print(
        "LIGHTNING ROD REPAIR REQUIRED:",
        "INTEGRITY:",
        integrity
    )

    if get_input_count(REPAIR_ITEM_ID) < REPAIR_QUANTITY:

        if not supply_repair_material():

            set_rod_status(
                "Waiting for storm glass",
                "warn"
            )

            return False

    if get_input_count(REPAIR_ITEM_ID) < REPAIR_QUANTITY:

        set_rod_status(
            "Repair material not available",
            "warn"
        )

        return False

    result = self.repair()

    status = getattr(result, "status", "unknown")
    message = getattr(result, "message", "")

    if status == "ok":

        integrity = self.integrity()

        print(
            "LIGHTNING ROD REPAIRED:",
            "INTEGRITY:",
            integrity
        )

        if integrity >= 1.0:

            set_rod_status(
                "Lightning rod repaired"
            )

            return True

        set_rod_status(
            "Repair verification failed",
            "warn"
        )

        return False

    if status == "no_op":

        return self.integrity() >= 1.0

    print(
        "LIGHTNING ROD REPAIR FAILED:",
        status,
        message
    )

    set_rod_status(
        "Repair failed: " + str(status),
        "warn"
    )

    return False


# ==========================================
# ENERGY MANAGEMENT
# ==========================================

def configure_emergency_reserve():

    try:

        # Reserve the entire lightning rod bank.
        # Battery power is therefore prioritized.
        capacity = self.capacity()

        result = self.set_emergency(capacity)

        status = getattr(result, "status", "unknown")
        message = getattr(result, "message", "")

        if status != "ok":

            print(
                "LIGHTNING ROD EMERGENCY CONFIG FAILED:",
                status,
                message
            )

            return False

        actual = self.emergency()

        print(
            "LIGHTNING ROD EMERGENCY RESERVE:",
            round(actual, 1),
            "/",
            round(capacity, 1),
            "Wh"
        )

        return True

    except Exception as error:

        print(
            "LIGHTNING ROD EMERGENCY CONFIG ERROR:",
            str(error)
        )

        return False


def report_energy():

    bank = self.bank()
    capacity = self.capacity()
    emergency = self.emergency()
    integrity = self.integrity()
    last_strike = self.last_strike()

    print(
        "LIGHTNING ROD:",
        self.id,
        "BANK:",
        round(bank, 1),
        "/",
        round(capacity, 1),
        "Wh",
        "EMERGENCY:",
        round(emergency, 1),
        "Wh",
        "INTEGRITY:",
        round(integrity, 3),
        "LAST STRIKE:",
        last_strike
    )


# ==========================================
# MAIN
# ==========================================

def run():

    print("==========================================")
    print("LIGHTNING ROD CONTROLLER v1.0")
    print("==========================================")

    print(
        "LIGHTNING ROD:",
        self.id,
        "OUTPOST:",
        self.outpost.id
    )

    reserve_configured = configure_emergency_reserve()

    if not reserve_configured:

        set_rod_status(
            "Emergency reserve configuration failed",
            "error"
        )

    else:

        set_rod_status(
            "Lightning rod monitoring started"
        )

    cycle = 0

    while True:

        try:

            if cycle % REPORT_INTERVAL_CYCLES == 0:
                report_energy()

            repair_if_needed()

        except Exception as error:

            print(
                "LIGHTNING ROD CYCLE ERROR:",
                str(error)
            )

            set_rod_status(
                "Lightning rod controller error",
                "error"
            )

        cycle += 1

        sleep(POLL_INTERVAL)


run()