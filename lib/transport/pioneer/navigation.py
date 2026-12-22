# ==========================================
# PIONEER NAVIGATION v1.3
# Pioneer movement, navigation and drive energy
# ==========================================

THROTTLE = 0.5
ARRIVAL_DISTANCE = 2
POLL_INTERVAL = 5

STANDARD_NAV_MODULE = "nav_module"
SPORT_NAV_MODULE = "nav_module_sport"

BASE_DRIVE_WH_PER_METER = 0.2728

STANDARD_DRIVE_ENERGY_MULTIPLIER = 1.0
SPORT_DRIVE_ENERGY_MULTIPLIER = 1.3


def get_drive_energy_multiplier(pioneer):

    modules = pioneer.modules()

    for slot in modules:

        if slot.module_id == SPORT_NAV_MODULE:

            return SPORT_DRIVE_ENERGY_MULTIPLIER

    return STANDARD_DRIVE_ENERGY_MULTIPLIER


def get_drive_energy_per_meter(
    pioneer,
    throttle=THROTTLE
):

    multiplier = get_drive_energy_multiplier(pioneer)

    return (
        BASE_DRIVE_WH_PER_METER
        * throttle
        * multiplier
    )


def travel_to(
    pioneer,
    target_x,
    target_y,
    throttle=THROTTLE,
    poll_interval=POLL_INTERVAL,
    arrival_distance=ARRIVAL_DISTANCE,
    abort_check=None
):

    print("=== PIONEER NAVIGATION START ===")
    print("Operation: TRAVEL")
    print("Throttle command:", throttle)

    start_wh = pioneer.battery.wh()

    print("Battery start:", round(start_wh, 3), "Wh")

    pioneer.nav.set_target(target_x, target_y)
    pioneer.nav.set_throttle(throttle)

    print("Vehicle status:", pioneer.status())

    aborted = False

    while pioneer.nav.get_distance_to(target_x, target_y) > arrival_distance:

        if abort_check is not None and abort_check():
            print("Navigation interrupted")
            aborted = True
            break

        sleep(poll_interval)

    pioneer.nav.brake()

    end_wh = pioneer.battery.wh()

    print("=== PIONEER NAVIGATION END ===")

    if aborted:
        print("Result: INTERRUPTED")
    else:
        print("Result: TARGET REACHED")

    print("Battery end:", round(end_wh, 3), "Wh")
    print("Battery consumed:", round(start_wh - end_wh, 3), "Wh")
    print("Vehicle status:", pioneer.status())

    return start_wh, end_wh


def return_to_base(
    pioneer,
    base_x,
    base_y,
    throttle=THROTTLE,
    poll_interval=POLL_INTERVAL,
    arrival_distance=ARRIVAL_DISTANCE
):

    print("=== PIONEER NAVIGATION START ===")
    print("Operation: RETURN")
    print("Throttle command:", throttle)

    start_wh = pioneer.battery.wh()

    print("Battery start:", round(start_wh, 3), "Wh")

    pioneer.nav.set_target(base_x, base_y)
    pioneer.nav.set_throttle(throttle)

    print("Vehicle status:", pioneer.status())

    while pioneer.nav.get_distance_to(base_x, base_y) > arrival_distance:

        sleep(poll_interval)

    pioneer.nav.brake()

    end_wh = pioneer.battery.wh()

    print("=== PIONEER NAVIGATION END ===")
    print("Result: BASE REACHED")
    print("Battery end:", round(end_wh, 3), "Wh")
    print("Battery consumed:", round(start_wh - end_wh, 3), "Wh")
    print("Vehicle status:", pioneer.status())

    return start_wh, end_wh
