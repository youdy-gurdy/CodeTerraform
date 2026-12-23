# ==========================================
# SALT COLLECTION v2.0
# Multi-pump route planning and collection
# ==========================================

from transport.pioneer.navigation import (
    travel_to,
    return_to_base,
    get_drive_energy_per_meter,
)

from transport.pioneer.delivery import unload_cargo
from transport.pioneer.power import swap_batteries


PLANET_ID = "nocturna"

MIN_SALT = 10
POLL_INTERVAL = 60
TRAVEL_THROTTLE = 1.0
BATTERY_MARGIN = 20
DELIVERY_RETRY_INTERVAL = 3


def distance_between(x1, y1, x2, y2):

    dx = x2 - x1
    dy = y2 - y1

    return (dx * dx + dy * dy) ** 0.5


def get_water_pumps():

    journal = get_component("journal")
    sites = journal.surveyed_sites(PLANET_ID)

    pumps = []

    for site in sites:

        if site.kind() != "water":
            continue

        if not site.has_pump():
            continue

        pump_id = site.pump_id()

        if not pump_id:
            continue

        pump = get_component(pump_id)

        if pump is None:
            continue

        salt_count = pump.output.count()

        if salt_count < MIN_SALT:
            continue

        pumps.append({
            "id": pump_id,
            "x": site.x,
            "y": site.y,
            "salt": salt_count,
        })

    return pumps


def plan_collection_route(
    pioneer,
    outpost_coords,
    sortie_distance,
    unavailable
):

    cargo_count = pioneer.cargo.count()
    cargo_capacity = pioneer.cargo.capacity()

    free_capacity = cargo_capacity - cargo_count

    if free_capacity <= 0:
        return []

    home_x = outpost_coords[0]
    home_y = outpost_coords[1]

    direct_distance = pioneer.nav.get_distance_to(
        home_x,
        home_y
    )

    # A measured drive profile is required to
    # protect the battery return reserve.

    try:

        energy_per_meter = get_drive_energy_per_meter(
            pioneer,
            TRAVEL_THROTTLE
        )

    except Exception as error:

        print("Drive energy estimate unavailable:", str(error))
        return []

    current_wh = pioneer.battery.wh()

    return_efficiency = 0

    current_trip_distance = (
        sortie_distance + direct_distance
    )

    if current_trip_distance > 0:
        return_efficiency = (
            cargo_count / current_trip_distance
        )

    candidates = [
        pump
        for pump in get_water_pumps()
        if pump["id"] not in unavailable
    ]

    route = []
    best_route = []
    best_efficiency = return_efficiency

    current_x = None
    current_y = None

    remaining_capacity = free_capacity
    route_distance = 0
    route_quantity = cargo_count

    first_leg = True

    while candidates and remaining_capacity > 0:

        nearest = None
        nearest_distance = None

        for pump in candidates:

            if first_leg:

                distance = pioneer.nav.get_distance_to(
                    pump["x"],
                    pump["y"]
                )

            else:

                distance = distance_between(
                    current_x,
                    current_y,
                    pump["x"],
                    pump["y"]
                )

            if (
                nearest_distance is None
                or distance < nearest_distance
            ):

                nearest = pump
                nearest_distance = distance

        if nearest is None:
            break

        candidates.remove(nearest)

        collectable = min(
            nearest["salt"],
            remaining_capacity
        )

        if collectable < MIN_SALT:
            continue

        route_distance += nearest_distance
        route_quantity += collectable
        remaining_capacity -= collectable

        current_x = nearest["x"]
        current_y = nearest["y"]

        first_leg = False

        pump_to_home = distance_between(
            current_x,
            current_y,
            home_x,
            home_y
        )

        total_distance = (
            sortie_distance
            + route_distance
            + pump_to_home
        )

        required_energy = (
            (route_distance + pump_to_home)
            * energy_per_meter
            + BATTERY_MARGIN
        )

        if current_wh < required_energy:
            break

        if total_distance <= 0:
            continue

        efficiency = route_quantity / total_distance

        # Keep the most efficient route prefix.
        # This allows several nearby pumps to be
        # evaluated together rather than individually.

        if efficiency > best_efficiency:

            best_efficiency = efficiency
            best_route = route + [nearest]

        route.append(nearest)

    return best_route


def collect_salt(pioneer, pump_id):

    pump = get_component(pump_id)

    if pump is None:
        print("Pump unavailable:", pump_id)
        return None

    available = pump.output.count()

    if available < MIN_SALT:
        print("Salt below minimum:", available)
        return 0

    free_capacity = (
        pioneer.cargo.capacity()
        - pioneer.cargo.count()
    )

    if free_capacity < MIN_SALT:
        print("Cargo capacity insufficient")
        return 0

    quantity = min(
        available,
        free_capacity
    )

    connection = pioneer.input.connect(pump_id)

    if connection.status != "ok":
        print("Pump connection failed:", connection.status)
        return None

    try:

        result = pioneer.input.take(
            "salt",
            quantity
        )

    finally:

        pioneer.input.disconnect()

    print(
        "Salt collected:",
        result.moved,
        "/",
        result.requested
    )

    return result.moved


def return_and_deliver(pioneer, outpost_id):

    outpost = get_component(outpost_id)

    if outpost is None:
        print("Outpost unavailable:", outpost_id)
        return False

    coords = outpost.coords()

    return_to_base(
        pioneer,
        coords[0],
        coords[1],
        throttle=TRAVEL_THROTTLE
    )

    print("Delivering all cargo")

    if not unload_cargo(
        pioneer,
        outpost_id,
        retry_interval=DELIVERY_RETRY_INTERVAL
    ):
        print("Cargo delivery failed")
        return False

    print("Cargo delivery completed")

    return True


def return_and_service(pioneer, outpost_id):

    if not return_and_deliver(pioneer, outpost_id):
        return False

    if not swap_batteries(pioneer, outpost_id):
        print("Battery service failed")
        return False

    print("Collection cycle completed")

    return True


def run(pioneer, outpost_id):

    print("=== SALT COLLECTION ===")

    outpost = get_component(outpost_id)

    if outpost is None:
        print("Outpost unavailable:", outpost_id)
        return False

    outpost_coords = outpost.coords()

    # Startup: deliver existing cargo.

    if not return_and_deliver(pioneer, outpost_id):
        print("Startup failed")
        return False

    sortie_distance = 0
    unavailable = set()

    while True:

        cargo_count = pioneer.cargo.count()
        cargo_capacity = pioneer.cargo.capacity()

        # Return when cargo is full.

        if cargo_count >= cargo_capacity:

            print("Cargo full. Returning.")

            if not return_and_service(pioneer, outpost_id):
                return False

            sortie_distance = 0
            unavailable.clear()
            continue

        route = plan_collection_route(
            pioneer,
            outpost_coords,
            sortie_distance,
            unavailable
        )

        # No route offers better overall efficiency
        # than returning directly.

        if not route:

            if cargo_count > 0:

                print(
                    "No worthwhile route. Returning."
                )

                if not return_and_service(pioneer, outpost_id):
                    return False

                sortie_distance = 0
                unavailable.clear()
                continue

            print("No collection target. Waiting.")
            sleep(POLL_INTERVAL)
            unavailable.clear()
            continue

        target = route[0]

        print(
            "Next pump:",
            target["id"],
            "Salt:",
            target["salt"],
            "Planned stops:",
            len(route)
        )

        leg_distance = pioneer.nav.get_distance_to(
            target["x"],
            target["y"]
        )

        travel_to(
            pioneer,
            target["x"],
            target["y"],
            throttle=TRAVEL_THROTTLE
        )

        sortie_distance += leg_distance

        moved = collect_salt(
            pioneer,
            target["id"]
        )

        if moved is None:
            print("Salt collection failed")
            return False

        if moved <= 0:

            unavailable.add(target["id"])

            if pioneer.cargo.count() == 0:
                print("No salt collected. Waiting.")
                sleep(POLL_INTERVAL)
                unavailable.clear()

            continue

        print(
            "Cargo:",
            pioneer.cargo.count(),
            "/",
            pioneer.cargo.capacity()
        )
