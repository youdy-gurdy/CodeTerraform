# ==========================================
# BIO EXTRACTOR v1.0
# Continuous multi-site biomass collection
#
# DESIGN:
# - Visit all selected biological sites.
# - Collect all available species at each target site.
# - Continue collecting without inventory limits.
# - Deliver all collected samples to the host outpost.
# - Recharge at the drone service station.
# - Skip sites during cooldown and revisit them later.
# - Support standard and large drone stations.
# - Log navigation and extraction state for diagnosis.
# ==========================================

OUTPOST_ID = "outpost_16"

VOLCANIC_SITES = [
    (750, 420),    # Site 9
    (680, -180),   # Site 6
    (-520, 670),     # Site 16
]

DRONE_SERVICE_ID = "drone_service_11"

THROTTLE = 1.0
POLL_INTERVAL = 5
ARRIVAL_DISTANCE = 2

CHARGE_TARGET = 1.0


# ==========================================
# DRONE STATUS
# ==========================================

def is_drone_stalled(drone):

    return drone.status() in (
        "scrambled",
        "stalled_no_battery",
        "stalled_no_oil",
        "stalled_no_route",
        "being_rescued"
    )


def cargo_count(drone, item_id):

    return drone.cargo.contents().get(item_id, 0)


def cargo_species(drone):

    found = []

    for item_id, count in drone.cargo.contents().items():

        if count > 0:
            found.append(item_id)

    return found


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
    print("CARGO:", drone.cargo.contents())
    print("==========================================")


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_components():

    outpost = get_component(OUTPOST_ID)

    if outpost is None:
        print("OUTPOST NOT FOUND:", OUTPOST_ID)
        return None, None

    station_refs = []

    for station_type in (
        "drone_station",
        "drone_station_large"
    ):

        refs = outpost.buildings(station_type)

        for ref in refs:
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

    if station.type_id not in (
        "drone_station",
        "drone_station_large"
    ):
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

def wait_for_station(drone, station_id):

    while drone.current_station() != station_id:

        if is_drone_stalled(drone):
            drone.set_status(
                "Station travel failed: " + drone.status(),
                "error"
            )
            return False

        sleep(POLL_INTERVAL)

    return True


def go_to_station(drone, station_id):

    if drone.current_station() == station_id:
        return True

    action = drone.go_to_station(station_id)

    if action.status != "ok":
        drone.set_status(
            "Station route rejected: " + action.status,
            "error"
        )
        return False

    drone.set_throttle(THROTTLE)

    return wait_for_station(drone, station_id)


# ==========================================
# CHARGING
# ==========================================

def charge_at_service_station(drone, service_station):

    if not go_to_station(drone, DRONE_SERVICE_ID):
        return False

    drone.set_status("Waiting for service station charging")

    while True:

        if drone.id not in service_station.get_docked():
            sleep(POLL_INTERVAL)
            continue

        charge_info = service_station.status(drone.id)

        if not isinstance(charge_info, dict):
            drone.set_status(
                "Invalid service station status",
                "error"
            )
            return False

        battery_wh = charge_info.get("battery_wh")
        capacity_wh = charge_info.get("capacity_wh")

        if (
            not isinstance(battery_wh, (int, float))
            or not isinstance(capacity_wh, (int, float))
            or capacity_wh <= 0
        ):
            drone.set_status(
                "Invalid battery information",
                "error"
            )
            return False

        if battery_wh >= capacity_wh * CHARGE_TARGET:
            drone.set_status("Charging complete")
            return True

        if is_drone_stalled(drone):
            drone.set_status(
                "Charging interrupted: " + drone.status(),
                "error"
            )
            return False

        sleep(POLL_INTERVAL)


def prepare_for_flight(drone, service_station):

    if drone.current_station() == DRONE_SERVICE_ID:

        if not charge_at_service_station(drone, service_station):
            return False

    if drone.current_station() != "":
        drone.undock()

    drone.set_throttle(THROTTLE)

    return True


# ==========================================
# SITE NAVIGATION
# ==========================================

def go_to_target(drone, target_x, target_y):

    if drone.current_station() != "":
        drone.undock()

    drone.set_throttle(THROTTLE)

    drone.set_status(
        "Traveling to biomass site: "
        + str(target_x) + ", " + str(target_y)
    )

    action = drone.go_to(target_x, target_y)

    if action.status != "ok":
        drone.set_status(
            "Biomass travel rejected: " + action.status,
            "error"
        )
        return False

    while drone.get_distance_to(target_x, target_y) > ARRIVAL_DISTANCE:

        if is_drone_stalled(drone):
            drone.set_status(
                "Biomass travel failed: " + drone.status(),
                "error"
            )
            return False

        if drone.battery.level() <= 0:
            drone.set_status(
                "Battery depleted during travel",
                "error"
            )
            return False

        sleep(POLL_INTERVAL)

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

        remaining = cargo_count(drone, item_id)

        if remaining <= 0:
            return True

        drone.cargo.unload(item_id, remaining)

        remaining_after = cargo_count(drone, item_id)

        if remaining_after <= 0:
            return True

        if remaining_after == remaining:
            drone.set_status(
                "Waiting for depot inventory capacity: " + item_id
            )

        sleep(POLL_INTERVAL)


def deliver_cargo(drone, station_id):

    species = cargo_species(drone)

    if not species:
        return True

    if not go_to_station(drone, station_id):
        return False

    for item_id in species:

        count = cargo_count(drone, item_id)

        drone.set_status(
            "Delivering " + item_id + ": " + str(count) + " t"
        )

        if not unload_item(drone, item_id):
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

        species = cargo_species(drone)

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

        if cargo_species(drone):
            drone.set_status("Cargo full")
            return "deliver"

        drone.set_status(
            "No cargo space but extractor is empty",
            "error"
        )
        return "error"

    if result.status == "cooling":

        if cargo_species(drone):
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
        "cargo=" + str(drone.cargo.contents())
    )

    return "error"


# ==========================================
# MAIN
# ==========================================

def run():

    drone = self

    journal = get_component("journal")

    if journal is None:
        drone.set_status("Journal not found", "error")
        return

    for target_x, target_y in VOLCANIC_SITES:

        if not journal.has_scanned(target_x, target_y):
            drone.set_status(
                "Target site has not been scanned: "
                + str(target_x) + ", " + str(target_y),
                "error"
            )
            return

    station, service_station = resolve_components()

    if station is None:
        drone.set_status(
            "Component resolution failed",
            "error"
        )
        return

    if cargo_species(drone):

        if not deliver_cargo(drone, station.id):
            return

    if not prepare_for_flight(drone, service_station):
        return

    while True:

        ready_site_found = False

        for target_x, target_y in GEOTHERMAL_SITES:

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


run()
