# ==========================================
# DRONE SERVICE v1.1
# Automatic charging and oil refueling
# ==========================================

CHARGE_TARGET = 1.0
REFUEL_TARGET = 1.0

POLL_INTERVAL = 5

TANK_BUILDING_TYPES = (
    "liquid_tank",
    "bulk_liquid_reservoir",
)


def get_oil_tank_ids(station):

    tank_ids = []

    for building_type in TANK_BUILDING_TYPES:

        for ref in station.outpost.buildings(
            building_type
        ):

            if ref.id in tank_ids:
                continue

            tank = get_component(ref.id)

            if tank is None:
                continue

            try:
                fluid = tank.fluid()
            except Exception:
                continue

            if fluid == "oil":
                tank_ids.append(tank.id)

    return tank_ids


def ensure_oil_connection(station):

    oil_tank_ids = get_oil_tank_ids(station)

    if not oil_tank_ids:
        return False

    connected_id = station.oil_in.connected_id()

    if connected_id in oil_tank_ids:
        return True

    target_id = oil_tank_ids[0]

    result = station.oil_in.connect(target_id)

    if getattr(result, "status", None) != "ok":
        station.set_status(
            "Oil tank connection failed: " + target_id,
            "warn"
        )
        return False

    if station.oil_in.connected_id() != target_id:
        station.set_status(
            "Oil tank connection verification failed",
            "warn"
        )
        return False

    station.set_status(
        "Oil tank connected: " + target_id
    )

    return True


def run():

    station = self

    station.set_status(
        "Drone service controller started"
    )

    while True:

        docked = station.get_docked()
        active = station.get_active()
        queue = station.get_queue()

        oil_available = ensure_oil_connection(station)

        for drone_id in docked:

            if drone_id in active or drone_id in queue:
                continue

            drone = get_component(drone_id)

            if drone is None:
                continue

            # --------------------------------------
            # HELICOPTER DRONE
            # --------------------------------------

            try:
                status = station.status(drone_id)

                oil_tons = status["oil_tons"]
                capacity_tons = status["capacity_tons"]

                oil_percent = (
                    oil_tons / capacity_tons
                    if capacity_tons > 0
                    else 1.0
                )

            except Exception:
                oil_percent = None

            if oil_percent is not None:

                if not oil_available:
                    continue

                if oil_percent >= REFUEL_TARGET:
                    continue

                result = station.refuel(
                    drone_id,
                    REFUEL_TARGET
                )

                if result.status not in (
                    "refueling",
                    "queued",
                    "target_reached"
                ):

                    station.set_status(
                        "Refuel request failed for "
                        + drone_id
                        + ": "
                        + result.status,
                        "warn"
                    )

                continue

            # --------------------------------------
            # ELECTRIC DRONE
            # --------------------------------------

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