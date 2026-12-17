# ==========================================
# BIO COLLECTION
# Continuous multi-site biomass collection
#
# DESIGN:
# - Receive biome-specific sites from the entrypoint.
# - Visit all selected biological sites.
# - Collect all available species at each target site.
# - Deliver collected samples to the host outpost.
# - Recharge at the drone service station.
# - Skip sites during cooldown and revisit them later.
# - Reuse shared drone transport helpers.
# - Request Depot permission before unloading.
# ==========================================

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
# SITE READINESS
# ==========================================

def is_site_ready(journal, target_x, target_y):

    return journal.is_ready(target_x, target_y)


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

        ready_site_found = False

        for target_x, target_y in sites:

            if not is_site_ready(journal, target_x, target_y):
                continue

            ready_site_found = True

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

            if result in ("deliver", "deliver_cooling"):

                if not deliver_cargo(drone, station.id):
                    return

                if not charge_at_service_station(
                    drone,
                    service_station
                ):
                    return

                continue

            if result == "cooling":
                drone.set_status(
                    "Site cooling; continuing to next site"
                )
                continue

            drone.set_status(
                "Unexpected extraction state",
                "error"
            )
            return

        if not ready_site_found:

            drone.set_status(
                "All biomass sites cooling; waiting for replenishment"
            )

            sleep(POLL_INTERVAL)