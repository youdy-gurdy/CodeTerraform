# ==========================================
# PUMP OPS CONTROLLER v1.0
#
# Startup:
# - Return to the configured outpost.
# - Deliver all Pioneer cargo.
#
# Main:
# - Monitors water pumps.
# - Prioritizes higher fill levels.
# - Visits nearer pumps first at the same priority.
# - Uses full throttle for all travel.
# ==========================================

from pump_ops.monitoring import monitor_water_pumps
from pump_ops.collection import collect_salt

from transport.pioneer.navigation import (
    travel_to,
    return_to_base,
)

from transport.pioneer.delivery import unload_cargo
from transport.pioneer.power import swap_batteries


POLL_INTERVAL = 60
TRAVEL_THROTTLE = 1.0


def return_and_service(pioneer, outpost_id):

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

    delivery_ok = unload_cargo(
        pioneer,
        outpost_id
    )

    if not delivery_ok:
        print("Cargo delivery failed")
        return False

    power_ok = swap_batteries(
        pioneer,
        outpost_id
    )

    return power_ok


def startup_delivery(pioneer, outpost_id):

    print("=== SALT COLLECTOR STARTUP ===")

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
        print("Startup cargo delivery failed")
        return False

    print("Startup cargo delivery completed")

    return True


def get_collection_targets(pioneer):

    targets = []

    for pump in monitor_water_pumps():

        if pump["priority"] > 0:
            targets.append(pump)

    # Higher priority first.
    # At the same priority, visit the nearest pump first.
    targets.sort(
        key=lambda pump: (
            -pump["priority"],
            pioneer.nav.get_distance_to(
                pump["x"],
                pump["y"]
            )
        )
    )

    return targets


def run(pioneer, outpost_id):

    print("=== WATER PUMP COLLECTION ===")

    if not startup_delivery(pioneer, outpost_id):
        print("Startup failed. Collection stopped.")
        return False

    while True:

        targets = get_collection_targets(pioneer)

        print("Collection targets:", len(targets))

        if not targets:
            print("No collection required")
            sleep(POLL_INTERVAL)
            continue

        for target in targets:

            pump_id = target["pump_id"]

            print(
                "Target:",
                pump_id,
                target["status"],
                target["salt_count"],
                "/",
                target["salt_capacity"]
            )

            travel_to(
                pioneer,
                target["x"],
                target["y"],
                throttle=TRAVEL_THROTTLE
            )

            result = collect_salt(pioneer, pump_id)

            print(
                "Collection:",
                result["status"],
                result["moved"]
            )

            if result["moved"] > 0:

                if not return_and_service(pioneer, outpost_id):
                    print("Vehicle service failed")
                    return False

            if not result["success"]:
                print("Collection failed:", pump_id)
                return False

        print("Collection cycle completed")
