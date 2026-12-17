# ==========================================
# MINING CONTROLLER v1.5
# Continuous mining with industrial and heavy drills
# ==========================================

from transport.pioneer.navigation import travel_to, return_to_base
from transport.pioneer.delivery import unload_cargo
from transport.pioneer.power import swap_batteries

from .operations import mine_resources, get_drill_power_w
from .site_selection import find_nearest_mining_site


BATTERY_HOLDER_MODULES = (
    "battery_holder_small",
    "battery_holder_medium",
    "battery_holder_large",
)

REQUIRED_BATTERIES = 4
MINIMUM_DRILL_HARDNESS = 3


def check_equipment(pioneer):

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
        if slot.module_id in BATTERY_HOLDER_MODULES
    ]

    if not battery_holder_slots:
        missing.append("Battery holder")

    battery_count = sum(
        slot.internal_items.count("portable_battery")
        for slot in battery_holder_slots
    )

    if battery_count < REQUIRED_BATTERIES:
        missing.append(
            "Portable batteries: expected at least "
            + str(REQUIRED_BATTERIES)
            + ", found "
            + str(battery_count)
        )

    drill = None

    try:
        drill = pioneer.drill

        if drill is None:
            missing.append("Drill module")
        else:
            hardness = drill.hardness_limit()

            if hardness < MINIMUM_DRILL_HARDNESS:
                missing.append(
                    "Industrial or heavy drill required; hardness limit: "
                    + str(hardness)
                )

    except Exception as error:
        missing.append("Drill unavailable: " + str(error))

    if missing:
        print("Equipment check failed")

        for item in missing:
            print("Missing or invalid:", item)

        return False

    drill_power = get_drill_power_w(drill)
    drill_speed = drill.speed_multiplier()

    print("Equipment check: OK")
    print("Battery holders:", len(battery_holder_slots))
    print("Portable batteries:", battery_count)
    print("Drill hardness limit:", hardness)
    print("Drill power:", drill_power, "W")
    print("Drill speed multiplier:", drill_speed)

    return True


def run(pioneer, mine_x=None, mine_y=None, outpost_id=None, item_id=None):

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

    print("=== CONTINUOUS MINING V1.5 ===")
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

    return_to_base(pioneer, base_x, base_y)
    unload_cargo(pioneer, outpost_id)
    swap_batteries(pioneer, outpost_id)

    if mining_mode == "item":

        target = find_nearest_mining_site(pioneer, item_id)

        if target is None:
            print("Mining aborted: no suitable mining site")
            return False

        mine_x, mine_y = target

    print("Mining target:", mine_x, mine_y)

    while True:

        cycle_start_wh = pioneer.battery.wh()

        print("=== NEW MINING CYCLE ===")
        print(
            "Cycle starting battery:",
            round(cycle_start_wh, 2),
            "Wh"
        )

        travel_start_wh, travel_end_wh = travel_to(
            pioneer,
            mine_x,
            mine_y
        )

        travel_consumed = travel_start_wh - travel_end_wh

        mined, mining_start_wh, mining_end_wh = mine_resources(
            pioneer,
            base_x,
            base_y,
            item_id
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

        unload_cargo(pioneer, outpost_id)
        swap_batteries(pioneer, outpost_id)

        print("Starting next mining cycle")