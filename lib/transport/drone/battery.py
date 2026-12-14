# ==========================================
# DRONE BATTERY v1.0
# Electric battery and helicopter fuel
# ==========================================


def battery_level(drone):

    return drone.battery.level()


def battery_capacity(drone):

    return drone.battery.capacity()


def battery_percent(drone):

    return drone.battery.percent()


def oil_level(drone):

    return drone.oil_tank.level()


def oil_capacity(drone):

    return drone.oil_tank.capacity()


def oil_percent(drone):

    return drone.oil_tank.percent()


def range_remaining(drone):

    return drone.range_remaining()


def has_range(
    drone,
    required_distance,
    reserve_distance=0
):

    available_distance = range_remaining(drone)

    return (
        available_distance
        >= required_distance + reserve_distance
    )


def get_throttle(drone):

    return drone.throttle()


def set_throttle(drone, rate):

    return drone.set_throttle(rate)