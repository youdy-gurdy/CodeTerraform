# ==========================================
# BIOMASS DEPOT v1.0
# Automatic sample replenishment
# ==========================================

from storage.core.query import (
    get_outpost_inventory_snapshot,
    get_outpost_counts,
)
from storage.logistics.transfer import execute_transfer


DESTINATION_OUTPOST = "outpost_11"

DEPOT_INTERVAL = 5
DEPOT_CAPACITY = 200
SAMPLE_TARGET = 406

DEPOT_OUTPOSTS = {
    "drone_station_lrg_13": (
        "outpost_15",
        (
            "ice_algae",
            "snow_moss",
            "frost_lichen",
            "cold_spores",
            "ice_crust",
            "frost_fungus",
        ),
    ),

    "drone_station_lrg_10": (
        "outpost_12",
        (
            "sea_algae",
            "tide_moss",
            "shore_lichen",
            "brine_plankton",
            "salt_crust",
            "coral_fungus",
        ),
    ),

    "drone_station_lrg_12": (
        "outpost_14",
        (
            "vent_algae",
            "steam_moss",
            "heat_lichen",
            "hot_spores",
            "heat_crust",
            "vent_fungus",
        ),
    ),

    "drone_station_lrg_14": (
        "outpost_16",
        (
            "sulfur_moss",
            "cinder_lichen",
            "ash_spores",
            "lava_algae",
            "magma_crust",
            "black_fungus",
        ),
    ),

    "drone_station_lrg_11": (
        "outpost_13",
        (
            "cave_moss",
            "stone_lichen",
            "crystal_spores",
            "deep_algae",
            "stone_mat",
            "cave_fungus",
        ),
    ),
}


ALL_SAMPLE_IDS = (
    "ice_algae",
    "snow_moss",
    "frost_lichen",
    "cold_spores",
    "ice_crust",
    "frost_fungus",

    "sea_algae",
    "tide_moss",
    "shore_lichen",
    "brine_plankton",
    "salt_crust",
    "coral_fungus",

    "vent_algae",
    "steam_moss",
    "heat_lichen",
    "hot_spores",
    "heat_crust",
    "vent_fungus",

    "sulfur_moss",
    "cinder_lichen",
    "ash_spores",
    "lava_algae",
    "magma_crust",
    "black_fungus",

    "cave_moss",
    "stone_lichen",
    "crystal_spores",
    "deep_algae",
    "stone_mat",
    "cave_fungus",
)


def get_stack_value(stack, key, default=None):

    try:
        return getattr(stack, key)
    except Exception:
        return default


def get_station_count(station, item_id):

    total = 0

    try:
        stacks = station.output.stacks()
    except Exception:
        return None

    for stack in stacks:

        stack_item = get_stack_value(stack, "id")

        if stack_item is None:
            stack_item = get_stack_value(
                stack,
                "item_id"
            )

        count = get_stack_value(
            stack,
            "count",
            0
        )

        if stack_item != item_id:
            continue

        if not isinstance(count, int) or count < 0:
            return None

        total += count

    return total


def get_destination_counts():

    snapshot = get_outpost_inventory_snapshot(
        DESTINATION_OUTPOST
    )

    if (
        not snapshot.get("success", False)
        or snapshot.get("errors")
    ):
        print(
            "DESTINATION INVENTORY SCAN FAILED:",
            snapshot.get("errors")
        )
        return None

    counts = get_outpost_counts(
        DESTINATION_OUTPOST,
        ALL_SAMPLE_IDS,
        snapshot
    )

    if not isinstance(counts, dict):
        return None

    return counts


def get_current_sample(samples, counts):

    for item_id in samples:

        delivered = counts.get(item_id, 0)

        if (
            not isinstance(delivered, (int, float))
            or delivered < 0
        ):
            return None

        if delivered < SAMPLE_TARGET:
            return item_id

    return None


def get_source_warehouses(outpost_id, item_id):

    snapshot = get_outpost_inventory_snapshot(
        outpost_id
    )

    if (
        not snapshot.get("success", False)
        or snapshot.get("errors")
    ):
        print(
            "SOURCE INVENTORY SCAN FAILED:",
            outpost_id,
            snapshot.get("errors")
        )
        return None

    candidates = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("outpost_id") != outpost_id:
            continue

        if equipment.get("type") != "warehouse":
            continue

        available = 0

        for stack in equipment.get("stacks", []):

            if stack.get("item_id") != item_id:
                continue

            if stack.get("properties") is not None:
                continue

            count = stack.get("count", 0)

            if (
                isinstance(count, int)
                and count > 0
            ):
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

    return candidates


def get_docked_drone(station):

    try:
        docked = station.get_docked()
    except Exception:
        return None

    if len(docked) != 1:
        return None

    drone = get_component(docked[0])

    if drone is None:
        return None

    return drone


def is_drone_cargo_empty(drone):

    try:
        contents = drone.cargo.contents()
    except Exception:
        return False

    for count in contents.values():

        if count > 0:
            return False

    return True


def replenish_depot(
    station,
    outpost_id,
    samples
):

    counts = get_destination_counts()

    if counts is None:
        return

    item_id = get_current_sample(
        samples,
        counts
    )

    if item_id is None:
        print(
            "DEPOT COMPLETED:",
            station.id
        )
        return

    delivered = counts.get(item_id, 0)

    station_count = get_station_count(
        station,
        item_id
    )

    if station_count is None:
        print("DEPOT STOCK READ FAILED")
        return

    if station_count > 0:
        return

    remaining = SAMPLE_TARGET - delivered

    if remaining <= 0:
        return

    transfer_quantity = min(
        DEPOT_CAPACITY,
        remaining
    )

    warehouses = get_source_warehouses(
        outpost_id,
        item_id
    )

    if warehouses is None:
        return

    if not warehouses:
        print(
            "SOURCE STOCK UNAVAILABLE:",
            item_id
        )
        return

    source = warehouses[0]

    transfer_quantity = min(
        transfer_quantity,
        source["count"]
    )

    if transfer_quantity <= 0:
        return

    print(
        "DEPOT REPLENISH:",
        item_id,
        "QUANTITY:",
        transfer_quantity,
        "SOURCE:",
        source["id"]
    )

    result = execute_transfer(
        source["id"],
        station.id,
        item_id,
        transfer_quantity,
        None
    )

    if not isinstance(result, dict):
        print("DEPOT TRANSFER INVALID RESULT")
        return

    if (
        result.get("success", False)
        and result.get("moved", 0) > 0
    ):

        print(
            "DEPOT REPLENISH SUCCESS:",
            item_id,
            "MOVED:",
            result.get("moved")
        )

    else:

        print(
            "DEPOT REPLENISH FAILED:",
            item_id,
            "STATUS:",
            result.get("status"),
            "MESSAGE:",
            result.get("message")
        )


def run():

    station = self

    config = DEPOT_OUTPOSTS.get(
        station.id
    )

    if config is None:
        print(
            "UNKNOWN BIOMASS DEPOT:",
            station.id
        )
        return

    outpost_id, samples = config

    print("BIOMASS DEPOT START:", station.id)
    print("SOURCE OUTPOST:", outpost_id)

    while True:

        try:

            drone = get_docked_drone(station)

            # Replenish only while exactly one drone is docked
            # and its cargo is empty.
            if (
                drone is not None
                and is_drone_cargo_empty(drone)
            ):

                replenish_depot(
                    station,
                    outpost_id,
                    samples
                )

        except Exception as error:

            print(
                "BIOMASS DEPOT ERROR:",
                str(error)
            )

        sleep(DEPOT_INTERVAL)


run()