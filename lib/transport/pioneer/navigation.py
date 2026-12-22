# ==========================================
# PIONEER NAVIGATION v1.4
# Pioneer movement, navigation and drive energy
# ==========================================

THROTTLE = 0.5
ARRIVAL_DISTANCE = 2
POLL_INTERVAL = 5

SPORT_NAV_MODULE = "nav_module_sport"

# Measured Pioneer drive consumption:
# nav_module_sport installed, throttle command 1.0 = 0.2475 Wh/m
MEASURED_DRIVE_THROTTLE = 1.0
MEASURED_DRIVE_WH_PER_METER = 0.2475


def get_drive_energy_per_meter(
    pioneer,
    throttle=THROTTLE
):

    has_sport_nav = any(
        slot.module_id == SPORT_NAV_MODULE
        for slot in pioneer.modules()
    )

    if (
        has_sport_nav
        and throttle == MEASURED_DRIVE_THROTTLE
    ):

        return MEASURED_DRIVE_WH_PER_METER

    raise ValueError(
        "Drive energy reference unavailable: "
        "measured condition is nav_module_sport "
        "with throttle command 1.0"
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
