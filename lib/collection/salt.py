# ==========================================
# SALT COLLECTION
# Water pump salt collection
# ==========================================

from transport.pioneer.navigation import (
    travel_to,
    return_to_base,
)

from transport.pioneer.delivery import unload_cargo
from transport.pioneer.power import swap_batteries


PLANET_ID = "nocturna"

MIN_SALT = 10
POLL_INTERVAL = 60
TRAVEL_THROTTLE = 1.0


def get_nearest_water_pump(pioneer):

    journal = get_component("journal")
    sites = journal.surveyed_sites(PLANET_ID)

    nearest_pump = None
    nearest_distance = None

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

        distance = pioneer.nav.get_distance_to(
            site.x,
            site.y
        )

        if (
            nearest_distance is None
            or distance < nearest_distance
        ):
            nearest_distance = distance

            nearest_pump = {
                "id": pump_id,
                "x": site.x,
                "y": site.y,
                "salt": salt_count,
            }

    return nearest_pump


def collect_salt(pioneer, pump_id):

    pump = get_component(pump_id)

    if pump is None:
        print("Pump unavailable:", pump_id)
        return None

    available = pump.output.count()

    if available < MIN_SALT:
        print("Salt below minimum:", available)
        return 0

    connection = pioneer.input.connect(pump_id)

    if connection.status != "ok":
        print("Pump connection failed:", connection.status)
        return None

    try:

        result = pioneer.input.take(
            "salt",
            available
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

    if not unload_cargo(pioneer, outpost_id):
        print("Cargo delivery failed")
        return False

    print("Cargo delivery completed")

    return True


def run(pioneer, outpost_id):

    print("=== SALT COLLECTION ===")

    # Startup: return to the configured outpost
    # and deliver all existing cargo.

    if not return_and_deliver(pioneer, outpost_id):
        print("Startup failed")
        return False

    while True:

        target = get_nearest_water_pump(pioneer)

        # No pump has at least MIN_SALT.
        if target is None:

            print("No collection target. Waiting.")
            sleep(POLL_INTERVAL)
            continue

        print(
            "Target:",
            target["id"],
            "Salt:",
            target["salt"]
        )

        # Travel to the nearest eligible pump.

        travel_to(
            pioneer,
            target["x"],
            target["y"],
            throttle=TRAVEL_THROTTLE
        )

        # Collect salt.

        moved = collect_salt(
            pioneer,
            target["id"]
        )

        if moved is None:
            print("Salt collection failed")
            return False

        if moved <= 0:
            continue

        # Return, deliver all cargo, and swap batteries.

        if not return_and_deliver(pioneer, outpost_id):
            print("Cargo delivery failed")
            return False

        if not swap_batteries(pioneer, outpost_id):
            print("Battery service failed")
            return False

        print("Collection cycle completed")
