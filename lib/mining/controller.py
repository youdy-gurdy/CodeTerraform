# ==========================================
# MINING CONTROLLER v1.1
# Continuous mining cycle orchestration
# ==========================================

from .navigation import travel_to_mine, return_to_base
from .operations import mine_resources
from .delivery import unload_cargo
from .power import swap_batteries
from .site_selection import find_nearest_mining_site


BATTERY_HOLDER_MODULE = "battery_holder_small"
REQUIRED_BATTERIES = 4


def check_equipment(pioneer):
    """
    Verify required Pioneer equipment before starting.
    """

    print("=== EQUIPMENT CHECK ===")

    modules = pioneer.modules()

    module_ids = [
        slot.module_id
        for slot in modules
        if slot.module_id is not None
    ]

    missing = []

    if "nav_module" not in module_ids:
        missing.append("Navigation module")

    battery_holder_slots = [
        slot
        for slot in modules
        if slot.module_id == BATTERY_HOLDER_MODULE
    ]

    if not battery_holder_slots:
        missing.append("Small battery holder")

    battery_count = sum(
        slot.internal_items.count("portable_battery")
        for slot in battery_holder_slots
    )

    if battery_count != REQUIRED_BATTERIES:
        missing.append(
            "Portable batteries: expected "
            + str(REQUIRED_BATTERIES)
            + ", found "
            + str(battery_count)
        )

    if "drill_module_industrial" not in module_ids:
        missing.append("Industrial drill")

    if missing:
        print("Equipment check failed")

        for item in missing:
            print("Missing or invalid:", item)

        return False

    print("Equipment check: OK")
    print("Portable batteries:", battery_count)

    return True


def run(pioneer, mine_x=None, mine_y=None, outpost_id=None, item_id=None):
    """
    Run continuous mining.
    """

    if item_id is not None:
        if outpost_id is None:
            print("Outpost ID required")
            return False
        mining_mode = "item"
    elif isinstance(mine_x, str) and isinstance(mine_y, str) and outpost_id is None:
        item_id = mine_x
        outpost_id = mine_y
        mining_mode = "item"
    elif mine_x is not None and mine_y is not None and outpost_id is not None:
        mining_mode = "coordinates"
    else:
        print("Invalid mining target")
        return False

    print("=== CONTINUOUS MINING V1.1 ===")
    print("Pioneer:", pioneer.id)
    print("Outpost:", outpost_id)

    if mining_mode == "item":
        print("Mining resource:", item_id)
    else:
        print("Mining target:", mine_x, mine_y)

    if not check_equipment(pioneer):
        print("Mining aborted: equipment check failed")
        return False

    outpost = get_component(outpost_id)

    if outpost is None:
        print("Outpost unavailable:", outpost_id)
        return False

    base_coords = outpost.coords()
    base_x = base_coords[0]
    base_y = base_coords[1]

    print("Base coordinates:", base_x, base_y)

    print("Startup return")

    return_to_base(
        pioneer,
        base_x,
        base_y
    )

    unload_cargo(
        pioneer,
        outpost_id
    )

    swap_batteries(
        pioneer,
        outpost_id
    )

    if mining_mode == "item":
        target = find_nearest_mining_site(pioneer, item_id)

        if target is None:
            print("Mining aborted: no suitable mining site")
            return False

        mine_x, mine_y = target

    print("Mining target:", mine_x, mine_y)

    while True:

        mined = 0

        cycle_start_wh = pioneer.battery.wh()

        print("=== NEW MINING CYCLE ===")
        print(
            "Cycle starting battery:",
            round(cycle_start_wh, 2),
            "Wh"
        )

        travel_start_wh, travel_end_wh = travel_to_mine(
            pioneer,
            mine_x,
            mine_y
        )

        travel_consumed = travel_start_wh - travel_end_wh

        mined, mining_start_wh, mining_end_wh = mine_resources(
            pioneer,
            base_x,
            base_y
        )

        mining_consumed = mining_start_wh - mining_end_wh

        return_start_wh, return_end_wh = return_to_base(
            pioneer,
            base_x,
            base_y
        )

        total_consumed = cycle_start_wh - return_end_wh

        print("=== BATTERY CONSUMPTION REPORT ===")
        print("Outbound:", round(travel_consumed, 2), "Wh")
        print("Mining:", round(mining_consumed, 2), "Wh")
        print(
            "Return:",
            round(return_start_wh - return_end_wh, 2),
            "Wh"
        )
        print(
            "Total cycle consumption:",
            round(total_consumed, 2),
            "Wh"
        )
        print("Battery remaining at base:", round(return_end_wh, 2), "Wh")
        print("Mining operations:", mined)

        unload_cargo(
            pioneer,
            outpost_id
        )

        swap_batteries(
            pioneer,
            outpost_id
        )

        print("Starting next mining cycle")