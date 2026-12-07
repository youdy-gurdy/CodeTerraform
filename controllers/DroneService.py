# ==========================================
# DRONE SERVICE v1.0
# Automatic charging for docked electric drones
# ==========================================

CHARGE_TARGET = 1.0
POLL_INTERVAL = 5


def run():

    station = self

    station.set_status(
        "Drone service controller started"
    )

    while True:

        docked = station.get_docked()
        active = station.get_active()
        queue = station.get_queue()

        for drone_id in docked:

            if drone_id in active or drone_id in queue:
                continue

            drone = get_component(drone_id)

            if drone is None:
                continue

            try:
                battery = drone.battery.percent()
            except Exception:
                continue

            if battery >= CHARGE_TARGET:
                continue

            result = station.charge(
                drone_id,
                CHARGE_TARGET
            )

            if result.status not in (
                "charging",
                "queued",
                "target_reached"
            ):

                station.set_status(
                    "Charge request failed for "
                    + drone_id
                    + ": "
                    + result.status,
                    "warn"
                )

        sleep(POLL_INTERVAL)


run()