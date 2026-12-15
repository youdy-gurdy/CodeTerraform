# ==========================================
# ESSENCE LIQUIFIER v1.2
#
# DESIGN:
# - Detect the host biome automatically.
# - Support all native lifeform samples across five biomes..
# - Prioritize warehouses with the highest stock for each sample.
# ==========================================

from storage.core.query import get_outpost_inventory_snapshot
from storage.logistics.transfer import execute_transfer

from production.utils.transfer import transfer_succeeded


# ==========================================
# CONFIGURATION
# ==========================================

INPUT_CAPACITY = 50

TANK_ID = "liquid_tank_22"

POLL_INTERVAL = 10


# ==========================================
# BIOME OUTPUT PORTS
# ==========================================

OUTPUT_PORTS = {

    "frozen": "frozen_essence_out",
    "coastal": "coastal_essence_out",
    "geothermal": "geothermal_essence_out",
    "volcanic": "volcanic_essence_out",
    "deep": "deep_essence_out",
}


# ==========================================
# BIOME SPECIES
# ==========================================

SPECIES_BY_BIOME = {

    "frozen": (
        "frost_fungus",
        "cold_spores",
        "ice_crust",
        "ice_algae",
        "snow_moss",
        "frost_lichen",
    ),

    "coastal": (
        "coral_fungus",
        "brine_plankton",
        "salt_crust",
        "sea_algae",
        "tide_moss",
        "shore_lichen",
    ),

    "geothermal": (
        "vent_fungus",
        "hot_spores",
        "heat_crust",
        "vent_algae",
        "steam_moss",
        "heat_lichen",
    ),

    "volcanic": (
        "black_fungus",
        "lava_algae",
        "magma_crust",
        "sulfur_moss",
        "cinder_lichen",
        "ash_spores",
    ),

    "deep": (
        "cave_fungus",
        "deep_algae",
        "stone_mat",
        "cave_moss",
        "stone_lichen",
        "crystal_spores",
    ),
}


# ==========================================
# OUTPUT CONNECTION
# ==========================================

def connect_output(machine, biome):

    port_name = OUTPUT_PORTS.get(biome)

    if not port_name:
        return False, "Unsupported biome: " + str(biome)

    output_port = getattr(
        machine,
        port_name,
        None
    )

    if output_port is None:
        return False, "Essence output port unavailable: " + port_name

    try:

        connection = output_port.connect(TANK_ID)

    except Exception as error:

        return False, "Essence output connection exception: " + str(error)

    if getattr(connection, "status", None) != "ok":

        return False, "Essence output connection failed: " + str(
            getattr(connection, "message", connection)
        )

    try:

        connected_id = output_port.connected_id()

    except Exception as error:

        return False, "Essence output verification failed: " + str(error)

    if connected_id != TANK_ID:

        return False, (
            "Essence output connection mismatch: "
            + str(connected_id)
        )

    return True, "Connected " + port_name + " to " + TANK_ID


# ==========================================
# INVENTORY
# ==========================================

def find_item_sources(equipment_list, item_id):

    sources = []

    for equipment in equipment_list:

        equipment_id = equipment.get("id")

        if not equipment_id:
            continue

        count = 0

        for stack in equipment.get("stacks", []):

            if stack.get("item_id") != item_id:
                continue

            if stack.get("properties") is not None:
                continue

            count += stack.get("count", 0)

        if count <= 0:
            continue

        sources.append({
            "id": equipment_id,
            "name": equipment.get("name", equipment_id),
            "count": count
        })

    # Use the warehouse with the highest stock first.

    sources.sort(
        key=lambda source: source["count"],
        reverse=True
    )

    return sources


def get_local_equipment(outpost_id):

    snapshot = get_outpost_inventory_snapshot(outpost_id)

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success", False)
        or snapshot.get("errors")
    ):
        return None, "Inventory scan failed"

    equipment_list = [
        equipment
        for equipment in snapshot.get("equipment", [])
        if equipment.get("outpost_id") == outpost_id
    ]

    return equipment_list, None


# ==========================================
# INPUT LOADING
# ==========================================

def load_input(machine, outpost_id, species_list):

    equipment_list, error = get_local_equipment(outpost_id)

    if error:
        return False, error

    # Build available species inventory.

    candidates = []

    for item_id in species_list:

        sources = find_item_sources(
            equipment_list,
            item_id
        )

        total_count = sum(
            source["count"]
            for source in sources
        )

        if total_count <= 0:
            continue

        candidates.append({
            "item_id": item_id,
            "count": total_count,
            "sources": sources
        })

    # Highest total inventory is used first.

    candidates.sort(
        key=lambda candidate: candidate["count"],
        reverse=True
    )

    if not candidates:
        return False, "No native lifeform samples available"

    # Load the highest-stock species.

    for candidate in candidates:

        item_id = candidate["item_id"]
        sources = candidate["sources"]

        remaining = INPUT_CAPACITY
        loaded = 0

        for source in sources:

            if remaining <= 0:
                break

            amount = min(
                remaining,
                source["count"]
            )

            if amount <= 0:
                continue

            try:

                result = execute_transfer(
                    source["id"],
                    machine.id,
                    item_id,
                    amount
                )

            except Exception as error:

                print(
                    "ESSENCE TRANSFER EXCEPTION:",
                    "source=" + str(source["id"]),
                    "destination=" + str(machine.id),
                    "item=" + str(item_id),
                    "quantity=" + str(amount),
                    "error=" + str(error)
                )

                return False, "Transfer exception: " + item_id

            if not transfer_succeeded(result, amount):

                print(
                    "ESSENCE TRANSFER FAILED:",
                    "source=" + str(source["id"]),
                    "source_name=" + str(source["name"]),
                    "destination=" + str(machine.id),
                    "item=" + str(item_id),
                    "quantity=" + str(amount),
                    "result=" + str(result)
                )

                machine.set_status(
                    "Input transfer failed: " + item_id,
                    "warn"
                )

                return False, "Transfer failed: " + item_id

            loaded += amount
            remaining -= amount

        if loaded > 0:

            machine.set_status(
                "Loaded " + str(loaded)
                + " t " + item_id
                + " | Stock: " + str(candidate["count"]) + " t",
                "info"
            )

            return True, "Input loaded"

    return False, "No native lifeform samples available"


# ==========================================
# MAIN
# ==========================================

def run():

    machine = self

    outpost = machine.outpost

    if outpost is None:

        machine.set_status(
            "No host outpost",
            "error"
        )

        return

    outpost_id = outpost.id
    biome = machine.biome()

    species_list = SPECIES_BY_BIOME.get(biome)

    if not species_list:

        machine.set_status(
            "Unsupported biome: " + str(biome),
            "error"
        )

        return

    # Connect the active biome output to the target tank.

    success, message = connect_output(
        machine,
        biome
    )

    if not success:

        machine.set_status(
            message,
            "error"
        )

        print(
            "ESSENCE OUTPUT CONNECTION FAILED:",
            "machine=" + str(machine.id),
            "biome=" + str(biome),
            "tank=" + TANK_ID,
            "message=" + str(message)
        )

        return

    machine.set_status(
        message,
        "info"
    )

    machine.set_status(
        "Essence liquifier started: " + biome,
        "info"
    )

    while True:

        reason = machine.stall_reason()

        if reason == "no_input":

            machine.set_status(
                "Searching for " + biome + " lifeform samples",
                "info"
            )

            success, message = load_input(
                machine,
                outpost_id,
                species_list
            )

            if not success:

                machine.set_status(
                    message,
                    "warn"
                )

            sleep(POLL_INTERVAL)
            continue

        if reason == "ok":

            machine.set_status(
                "Liquifying " + biome + " lifeform samples",
                "info"
            )

            sleep(POLL_INTERVAL)
            continue

        if reason == "output_full":

            machine.set_status(
                "Essence output full: " + TANK_ID,
                "warn"
            )

            sleep(POLL_INTERVAL)
            continue

        if reason == "unconnected":

            machine.set_status(
                "Essence output is not connected to " + TANK_ID,
                "warn"
            )

            sleep(POLL_INTERVAL)
            continue

        if reason == "no_biome":

            machine.set_status(
                "No valid host biome",
                "error"
            )

            return

        machine.set_status(
            "Unknown stall reason: " + str(reason),
            "warn"
        )

        sleep(POLL_INTERVAL)


run()