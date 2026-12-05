# ==========================================
# DRONE SERVICE v1.0
# Automatic electric drone charging management
# ==========================================

DRONE_ID = "drone_1"

CHARGE_TARGET = 0.95
POLL_INTERVAL = 5


def run():

    station = self

    station.set_status(
        "Drone service controller started"
    )

    while True:

        docked = station.get_docked()

        if DRONE_ID not in docked:
            sleep(POLL_INTERVAL)
            continue

        active = station.get_active()
        queue = station.get_queue()

        if DRONE_ID in active or DRONE_ID in queue:
            sleep(POLL_INTERVAL)
            continue

        drone = get_component(DRONE_ID)

        if drone.battery.percent() >= CHARGE_TARGET:
            sleep(POLL_INTERVAL)
            continue

        station.set_status(
            "Starting charge for " + DRONE_ID
        )

        result = station.charge(
            DRONE_ID,
            CHARGE_TARGET
        )

        if result.status in (
            "charging",
            "queued",
            "target_reached"
        ):
            station.set_status(
                "Charge request accepted: " + result.status
            )
        else:
            station.set_status(
                "Charge request failed: " + result.status,
                "error"
            )

        sleep(POLL_INTERVAL)


run()
