# ==========================================
# BIO COLLECTION
# Capacity-aware, stock-priority biomass collection
#
# DESIGN:
# - Receive biome-specific sites from the entrypoint.
# - Prioritize sites containing the least-stocked available
#   Life Form at the host outpost.
# - Skip sites during cooldown.
# - Check all remaining samples at each site before departure.
# - Visit only sites whose complete sample output fits in Warehouses.
# - Collect available species through the existing extractor flow.
# - Return to the host outpost after every extraction.
# - Deliver collected samples before selecting another site.
# - Recharge at the drone service station.
# - Reuse shared drone transport helpers.
# - Request Depot permission before unloading.
# ==========================================

from storage.core.destinations import get_destinations
from storage.core.query import get_outposts_snapshot

from transport.drone import cargo
from transport.drone import navigation
from transport.drone import service
from transport.drone import client


THROTTLE = 1.0
POLL_INTERVAL = 5
ARRIVAL_DISTANCE = 2
CHARGE_TARGET = 1.0


DRONE_STATION_TYPES = (
    "drone_station",
    "drone_station_large",
)


# ==========================================
# EXTRACTION DIAGNOSTICS
# ==========================================

def log_site_state(drone, journal, target_x, target_y, label):

    distance = drone.get_distance_to(target_x, target_y)
    ready = journal.is_ready(target_x, target_y)

    print("==========================================")
    print("BIO EXTRACTION DIAGNOSTIC:", label)
    print("TARGET X:", target_x)
    print("TARGET Y:", target_y)
    print("DISTANCE:", distance)
    print("DRONE STATUS:", drone.status())
    print("CURRENT STATION:", drone.current_station())
    print("SITE READY:", ready)
    print("CARGO:", cargo.contents(drone))
    print("==========================================")


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_components(outpost_id):

    outpost = get_component(outpost_id)

    if outpost is None:
        print("OUTPOST NOT FOUND:", outpost_id)
        return None, None

    station_refs = []

    for station_type in DRONE_STATION_TYPES:

        for ref in outpost.buildings(station_type):
            station_refs.append(ref)

    if len(station_refs) == 0:
        print("DRONE STATION NOT FOUND")
        return None, None

    if len(station_refs) > 1:
        print("MULTIPLE DRONE STATIONS FOUND:", len(station_refs))

        for ref in station_refs:
            print("STATION:", ref.id)

        return None, None

    station = get_component(station_refs[0].id)

    if station is None:
        print("DRONE STATION COMPONENT NOT FOUND:", station_refs[0].id)
        return None, None

    if station.type_id not in DRONE_STATION_TYPES:
        print("INVALID DRONE STATION TYPE:", station.type_id)
        return None, None

    print("DRONE STATION:", station.id)
    print("DRONE STATION TYPE:", station.type_id)

    service_refs = outpost.buildings("drone_service_station")

    if len(service_refs) != 1:
        print("INVALID SERVICE STATION COUNT:", len(service_refs))
        return None, None

    service_station = get_component(service_refs[0].id)

    if (
        service_station is None
        or service_station.type_id != "drone_service_station"
    ):
        print("SERVICE STATION NOT FOUND")
        return None, None

    print("DRONE SERVICE STATION:", service_station.id)

    return station, service_station


# ==========================================
# INVENTORY SNAPSHOT
# ==========================================

def get_inventory_snapshot(outpost_id):

    try:
        snapshot = get_outposts_snapshot([outpost_id])

    except Exception as error:
        print("INVENTORY SCAN FAILED:", error)
        return None

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success", False)
        or snapshot.get("errors")
    ):
        errors = (
            snapshot.get("errors")
            if isinstance(snapshot, dict)
            else "INVALID SNAPSHOT"
        )

        print("INVENTORY SCAN FAILED:", errors)
        return None

    return snapshot


# ==========================================
# STATION INVENTORY
# ==========================================

def get_stack_value(stack, key, default=None):

    try:
        return getattr(stack, key)
    except Exception:
        return default


def get_station_material_count(station, item_id):

    try:
        stacks = station.output.stacks()

    except Exception:
        return None

    total = 0

    for stack in stacks:

        stack_item = get_stack_value(stack, "id")

        if stack_item is None:
            stack_item = get_stack_value(stack, "item_id")

        count = get_stack_value(stack, "count", 0)

        if stack_item != item_id:
            continue

        if not isinstance(count, int) or count < 0:
            return None

        total += count

    return total


# ==========================================
# SITE SAMPLE INFORMATION
# ==========================================

def get_site_requests(journal, target_x, target_y):

    try:
        result = journal.coord_info(
            target_x,
            target_y
        )

    except Exception as error:
        print(
            "SITE INFO FAILED:",
            target_x,
            target_y,
            error
        )
        return None

    if result is None:
        print("SITE INFO IS EMPTY:", target_x, target_y)
        return None

    try:
        if result.is_empty:
            print("SITE HAS NO SAMPLE DATA:", target_x, target_y)
            return None

        life_forms = result.life_forms

    except Exception as error:
        print(
            "INVALID SITE INFO:",
            target_x,
            target_y,
            error
        )
        return None

    requests = []

    for sample in life_forms:

        try:
            item_id = sample.type
            remaining = sample.remaining_tons

        except Exception as error:
            print("INVALID LIFE FORM SAMPLE:", error)
            return None

        if not isinstance(item_id, str) or not item_id:
            print("INVALID SAMPLE TYPE:", item_id)
            return None

        if not isinstance(remaining, (int, float)) or remaining < 0:
            print(
                "INVALID SAMPLE REMAINING:",
                item_id,
                remaining
            )
            return None

        if remaining <= 0:
            continue

        requests.append({
            "item_id": item_id,
            "quantity": remaining,
            "properties": None,
        })

    if not requests:
        print(
            "NO REMAINING SAMPLES:",
            target_x,
            target_y
        )
        return None

    return requests


# ==========================================
# WAREHOUSE CAPACITY
# ==========================================

def has_site_warehouse_capacity(
    outpost_id,
    station,
    requests,
    snapshot
):

    if snapshot is None or not requests:
        return False

    # Include material already waiting in the Drone Station output.
    # All species are checked together so empty Warehouse slots
    # cannot be allocated independently to multiple species.

    combined_requests = []

    for request in requests:

        item_id = request["item_id"]
        quantity = request["quantity"]

        station_count = get_station_material_count(
            station,
            item_id
        )

        if station_count is None:
            print(
                "STATION INVENTORY CHECK FAILED:",
                item_id
            )
            return False

        combined_requests.append({
            "item_id": item_id,
            "quantity": quantity + station_count,
            "properties": request.get("properties"),
        })

    try:
        result = get_destinations(
            outpost_id,
            combined_requests,
            ("warehouse",),
            snapshot=snapshot
        )

    except Exception as error:
        print("WAREHOUSE CAPACITY CHECK FAILED:", error)
        return False

    if not isinstance(result, dict):
        print("INVALID DESTINATION RESULT")
        return False

    if not result.get("success", False):
        print(
            "WAREHOUSE CAPACITY INSUFFICIENT:",
            result.get("reason")
        )

        for item in result.get("items", []):

            print(
                "CAPACITY:",
                item.get("item_id"),
                "REQUIRED:",
                item.get("requested"),
                "ALLOCATED:",
                item.get("allocated"),
                "UNALLOCATED:",
                item.get("unallocated")
            )

        return False

    for item in result.get("items", []):

        if item.get("unallocated", 0) != 0:
            print(
                "WAREHOUSE CAPACITY INCOMPLETE:",
                item.get("item_id"),
                item.get("unallocated")
            )
            return False

    print("ALL SAMPLE WAREHOUSE CAPACITY AVAILABLE")

    for item in result.get("items", []):

        print(
            "CAPACITY READY:",
            item.get("item_id"),
            item.get("requested")
        )

    return True


# ==========================================
# SITE PRIORITY
# ==========================================

def get_outpost_material_counts(snapshot, outpost_id):

    outposts = snapshot.get("outposts", {})

    outpost = outposts.get(outpost_id)

    if not isinstance(outpost, dict):
        return None

    material_totals = outpost.get("material_totals")

    if not isinstance(material_totals, dict):
        return None

    return material_totals


def get_site_priority(requests, inventory):

    if not requests or inventory is None:
        return None

    lowest_item_id = None
    lowest_count = None

    for request in requests:

        item_id = request["item_id"]
        count = inventory.get(item_id, 0)

        if not isinstance(count, (int, float)) or count < 0:
            return None

        if (
            lowest_count is None
            or count < lowest_count
        ):
            lowest_item_id = item_id
            lowest_count = count

    if lowest_item_id is None:
        return None

    return lowest_count, lowest_item_id


# ==========================================
# SITE SELECTION
# ==========================================

def select_ready_site(
    journal,
    station,
    outpost_id,
    sites
):

    snapshot = get_inventory_snapshot(outpost_id)

    if snapshot is None:
        return None

    inventory = get_outpost_material_counts(
        snapshot,
        outpost_id
    )

    if inventory is None:
        print("OUTPOST INVENTORY DATA INVALID:", outpost_id)
        return None

    candidates = []

    for site_index, site in enumerate(sites):

        target_x, target_y = site

        # Cooldown or another active extraction:
        # skip this site and consider the next candidate.
        if not journal.is_ready(target_x, target_y):
            continue

        requests = get_site_requests(
            journal,
            target_x,
            target_y
        )

        if requests is None:
            continue

        priority = get_site_priority(
            requests,
            inventory
        )

        if priority is None:
            print(
                "SITE PRIORITY CHECK FAILED:",
                target_x,
                target_y
            )
            continue

        stock_count, item_id = priority

        candidates.append((
            stock_count,
            site_index,
            target_x,
            target_y,
            item_id,
            requests,
        ))

    # Lowest current stock first.
    # The original SITES order is retained when counts are equal.
    candidates.sort(
        key=lambda candidate: (
            candidate[0],
            candidate[1]
        )
    )

    for candidate in candidates:

        (
            stock_count,
            site_index,
            target_x,
            target_y,
            item_id,
            requests,
        ) = candidate

        if not has_site_warehouse_capacity(
            outpost_id,
            station,
            requests,
            snapshot
        ):
            print(
                "SITE SKIPPED (WAREHOUSE CAPACITY):",
                target_x,
                target_y
            )
            continue

        print(
            "SITE SELECTED:",
            target_x,
            target_y
        )

        print(
            "LOWEST STOCK SAMPLE:",
            item_id,
            "STOCK:",
            stock_count
        )

        return target_x, target_y

    return None


# ==========================================
# STATION NAVIGATION
# ==========================================

def go_to_station(drone, station_id):

    if navigation.travel_to_station(
        drone,
        station_id,
        THROTTLE,
        POLL_INTERVAL
    ):
        return True

    drone.set_status(
        "Station travel failed: " + str(drone.status()),
        "error"
    )
    return False


# ==========================================
# CHARGING
# ==========================================

def charge_at_service_station(drone, service_station):

    drone.set_status("Waiting for service station charging")

    if not service.charge_at_station(
        drone,
        service_station,
        THROTTLE,
        CHARGE_TARGET,
        POLL_INTERVAL
    ):
        drone.set_status(
            "Charging interrupted: " + str(drone.status()),
            "error"
        )
        return False

    drone.set_status("Charging complete")
    return True


def prepare_for_flight(drone, service_station):

    if drone.current_station() == service_station.id:

        if not charge_at_service_station(drone, service_station):
            return False

    if not navigation.undock(drone, POLL_INTERVAL):
        drone.set_status(
            "Undock failed: " + str(drone.status()),
            "error"
        )
        return False

    if not navigation.set_throttle(drone, THROTTLE):
        drone.set_status("Throttle setting failed", "error")
        return False

    return True


# ==========================================
# SITE NAVIGATION
# ==========================================

def go_to_target(drone, target_x, target_y):

    drone.set_status(
        "Traveling to biomass site: "
        + str(target_x) + ", " + str(target_y)
    )

    if not navigation.travel_to_coordinates(
        drone,
        target_x,
        target_y,
        THROTTLE,
        ARRIVAL_DISTANCE,
        POLL_INTERVAL
    ):
        drone.set_status(
            "Biomass travel failed: " + str(drone.status()),
            "error"
        )
        return False

    if drone.battery.level() <= 0:
        drone.set_status(
            "Battery depleted during travel",
            "error"
        )
        return False

    drone.set_status(
        "Arrived at biomass site: "
        + str(target_x) + ", " + str(target_y)
    )

    return True


# ==========================================
# CARGO DELIVERY
# ==========================================

def unload_item(drone, item_id):

    while True:

        remaining = cargo.count(drone, item_id)

        if remaining <= 0:
            return True

        moved = cargo.unload(
            drone,
            item_id,
            remaining
        )

        after = cargo.count(drone, item_id)

        if after <= 0:
            return True

        if moved <= 0 or after >= remaining:
            print(
                "BIO UNLOAD MADE NO PROGRESS:",
                item_id,
                "REMAINING:",
                after
            )
            return False


def deliver_cargo(drone, station_id):

    species = cargo.items(drone)

    if not species:
        return True

    if not go_to_station(drone, station_id):
        return False

    def unload_all_species():

        for item_id in species:

            count = cargo.count(drone, item_id)

            drone.set_status(
                "Delivering " + item_id + ": " + str(count) + " t"
            )

            if not unload_item(drone, item_id):
                return False

        return True

    drone.set_status("Waiting for Depot unload permission")

    if not client.unload_with_permission(
        drone,
        station_id,
        unload_all_species,
        POLL_INTERVAL
    ):
        drone.set_status(
            "Biomass cargo delivery failed",
            "error"
        )
        return False

    drone.set_status("Cargo delivery complete")
    return True


# ==========================================
# EXTRACTION
# ==========================================

def extract_at_site(drone, journal, target_x, target_y):

    log_site_state(
        drone,
        journal,
        target_x,
        target_y,
        "BEFORE EXTRACT"
    )

    result = drone.bio_extractor.extract()

    if result.status == "ok":

        species = cargo.items(drone)

        if not species:
            drone.set_status(
                "Extraction succeeded but cargo is empty",
                "error"
            )
            return "error"

        drone.set_status(
            "Extraction complete: "
            + ", ".join(species)
        )

        return "deliver"

    if result.status == "no_cargo_space":

        if cargo.items(drone):
            drone.set_status("Cargo full")
            return "deliver"

        drone.set_status(
            "No cargo space but extractor is empty",
            "error"
        )
        return "error"

    if result.status == "cooling":

        if cargo.items(drone):
            drone.set_status(
                "Extraction cooling; delivering collected samples"
            )
            return "deliver_cooling"

        return "cooling"

    if result.status == "busy":

        sleep(POLL_INTERVAL)
        return "busy"

    if result.status == "not_at_location":

        log_site_state(
            drone,
            journal,
            target_x,
            target_y,
            "NOT AT LOCATION"
        )

    drone.set_status(
        "Extraction failed: " + result.status,
        "error"
    )

    print(
        "BIO EXTRACTION FAILED:",
        "status=" + str(result.status),
        "target=(" + str(target_x) + ", " + str(target_y) + ")",
        "distance=" + str(
            drone.get_distance_to(target_x, target_y)
        ),
        "drone_status=" + str(drone.status()),
        "site_ready=" + str(
            journal.is_ready(target_x, target_y)
        ),
        "cargo=" + str(cargo.contents(drone))
    )

    return "error"


# ==========================================
# MAIN
# ==========================================

def run(drone, outpost_id, sites):

    if not sites:
        drone.set_status("No biomass sites configured", "error")
        return

    journal = get_component("journal")

    if journal is None:
        drone.set_status("Journal not found", "error")
        return

    for target_x, target_y in sites:

        if not journal.has_scanned(target_x, target_y):
            drone.set_status(
                "Target site has not been scanned: "
                + str(target_x) + ", " + str(target_y),
                "error"
            )
            return

    station, service_station = resolve_components(outpost_id)

    if station is None:
        drone.set_status(
            "Component resolution failed",
            "error"
        )
        return

    if cargo.items(drone):

        if not deliver_cargo(drone, station.id):
            return

    if not prepare_for_flight(drone, service_station):
        return

    while True:

        selected_site = select_ready_site(
            journal,
            station,
            outpost_id,
            sites
        )

        if selected_site is None:

            drone.set_status(
                "Waiting for a ready site with full warehouse capacity"
            )

            sleep(POLL_INTERVAL)
            continue

        target_x, target_y = selected_site

        if not go_to_target(drone, target_x, target_y):
            return

        result = extract_at_site(
            drone,
            journal,
            target_x,
            target_y
        )

        if result == "error":
            return

        if result == "busy":
            continue

        if result == "cooling":
            drone.set_status(
                "Site cooling; checking other sites"
            )
            continue

        if result in ("deliver", "deliver_cooling"):

            if not deliver_cargo(drone, station.id):
                return

            if not charge_at_service_station(
                drone,
                service_station
            ):
                return

            # The next iteration obtains a fresh inventory snapshot,
            # recalculates stock priority, and selects another site.
            continue

        drone.set_status(
            "Unexpected extraction state",
            "error"
        )
        return