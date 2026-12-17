# ==========================================
# PUMP OPS CONTROLLER v1.0
#
# Continuously monitors water pumps and
# dispatches collection by salt fill priority.
# ==========================================

from pump_ops.monitoring import monitor_water_pumps
from pump_ops.collection import collect_salt

from transport.pioneer.navigation import travel_to
from transport.pioneer.operations import return_and_service


POLL_INTERVAL = 60


def get_collection_targets():

    targets = []

    for pump in monitor_water_pumps():

        if pump["priority"] > 0:
            targets.append(pump)

    targets.sort(
        key=lambda pump: (
            -pump["priority"],
            -pump["fill_ratio"]
        )
    )

    return targets


def run(pioneer, outpost_id):

    print("=== WATER PUMP COLLECTION ===")

    while True:

        targets = get_collection_targets()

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
                target["y"]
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