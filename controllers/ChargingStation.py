# ==========================================
# VEHICLE CHARGING STATION CONTROLLER v1.0
# Automatically charge docked vehicles
# and rescue stranded Pioneers
# ==========================================


TARGET_LEVEL = 1.0
POLL_INTERVAL = 5


def manage_charging(station):

    docked = station.get_docked()
    queue = station.get_queue()
    active = station.get_active()

    managed = queue + active

    for vehicle_id in docked:

        if vehicle_id in managed:
            continue

        status = station.status(vehicle_id)

        if status["state"] == "target_reached":
            continue

        if status["state"] in (
            "not_docked",
            "missing",
            "station_offline"
        ):
            continue

        # Do not start charging while a vehicle
        # still has cargo waiting for delivery.

        vehicle = get_component(vehicle_id)

        if vehicle is not None:

            try:

                cargo_count = vehicle.cargo.count()

            except Exception:

                cargo_count = 0

            if cargo_count > 0:

                print(
                    "Charging postponed:",
                    vehicle_id,
                    "Undelivered cargo:",
                    cargo_count
                )

                continue

        result = station.charge(
            vehicle_id,
            TARGET_LEVEL
        )

        if result.status in ("charging", "queued"):
            print(
                "Charging registered:",
                vehicle_id,
                result.status
            )

        elif result.status == "target_reached":
            print("Target already reached:", vehicle_id)

        else:
            print(
                "Charging rejected:",
                vehicle_id,
                result.status,
                result.message
            )

    return docked, active, queue


def manage_rescue(station):

    if station.is_rescuing():
        print(
            "Rescue in progress:",
            station.get_rescue_target()
        )
        return

    fleet = get_component("fleet")

    if fleet is None:
        print("Fleet unavailable")
        return

    for vehicle_ref in fleet.vehicles():

        if vehicle_ref.kind != "pioneer":
            continue

        pioneer = get_component(vehicle_ref.id)

        if pioneer is None:
            continue

        if pioneer.status() != "stranded":
            continue

        if pioneer.rescue_status() != "none":
            continue

        result = station.dispatch_rescue(
            pioneer.id,
            TARGET_LEVEL
        )

        if result.status == "ok":
            print("RESCUE DISPATCHED:", pioneer.id)
            return

        elif result.status == "already_dispatched":
            print("Rescue already assigned:", pioneer.id)
            return

        else:
            print(
                "RESCUE FAILED:",
                pioneer.id,
                result.status,
                result.message
            )

            return

    print("No stranded Pioneer found")


def run(station):

    station_id = station.id

    station.set_status(
        "Vehicle charging and rescue controller started"
    )

    while True:

        docked, active, queue = manage_charging(station)

        manage_rescue(station)

        print(
            "Station:",
            station_id,
            "Docked:",
            len(docked),
            "Active:",
            len(active),
            "Queued:",
            len(queue)
        )

        station.set_status(
            "Docked: "
            + str(len(docked))
            + " | Charging: "
            + str(len(active))
            + " | Queued: "
            + str(len(queue))
            + " | Rescue: "
            + (
                station.get_rescue_target()
                if station.is_rescuing()
                else "Idle"
            )
        )

        sleep(POLL_INTERVAL)


run(self)
