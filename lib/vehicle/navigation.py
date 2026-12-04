# ==========================================
# VEHICLE NAVIGATION v1.1
# Vehicle navigation and base return
# ==========================================

THROTTLE = 0.5
ARRIVAL_DISTANCE = 2
POLL_INTERVAL = 5


def travel_to(
    pioneer,
    target_x,
    target_y,
    throttle=THROTTLE,
    poll_interval=POLL_INTERVAL,
    arrival_distance=ARRIVAL_DISTANCE,
    abort_check=None
):

    print("Traveling to target")

    start_wh = pioneer.battery.wh()
    aborted = False

    pioneer.nav.set_target(target_x, target_y)
    pioneer.nav.set_throttle(throttle)

    while pioneer.nav.get_distance_to(target_x, target_y) > arrival_distance:

        if abort_check is not None and abort_check():
            print("Travel interrupted")
            aborted = True
            break

        print("Traveling:", pioneer.battery.wh(), "Wh")
        sleep(poll_interval)

    pioneer.nav.brake()

    end_wh = pioneer.battery.wh()

    if aborted:
        print("Travel stopped before reaching target")
    else:
        print("Target reached")

    print("Travel consumption:", round(start_wh - end_wh, 2), "Wh")

    return start_wh, end_wh


def return_to_base(
    pioneer,
    base_x,
    base_y,
    throttle=THROTTLE,
    poll_interval=POLL_INTERVAL,
    arrival_distance=ARRIVAL_DISTANCE
):

    start_wh = pioneer.battery.wh()

    print("Returning to base")
    print("Return battery:", round(start_wh, 2), "Wh")

    pioneer.nav.set_target(base_x, base_y)
    pioneer.nav.set_throttle(throttle)

    while pioneer.nav.get_distance_to(base_x, base_y) > arrival_distance:

        print("Returning:", pioneer.battery.wh(), "Wh")
        sleep(poll_interval)

    pioneer.nav.brake()

    end_wh = pioneer.battery.wh()

    print("Base reached")
    print("Return consumption:", round(start_wh - end_wh, 2), "Wh")
    print("Battery remaining:", round(end_wh, 2), "Wh")

    return start_wh, end_wh
