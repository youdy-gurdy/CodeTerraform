# ==========================================
# BIO SCANNER v1.0
# Drone biological POI scanning and service return
# ==========================================

DRONE_SERVICE_ID = "drone_service_1"

THROTTLE = 0.5
POLL_INTERVAL = 5
ARRIVAL_DISTANCE = 2

CHARGE_TARGET = 0.95
RETURN_BATTERY_PERCENT = 0.45

MAX_SCAN_RETRIES = 3


def battery_wh(drone):
    return drone.battery.level()


def find_nearest_poi(nocturna, journal, drone, attempted):

    nearest = None
    nearest_distance = None

    for point in nocturna.points_of_interest():

        coordinates = (point.x, point.y)

        if point.scanned:
            continue

        if journal.has_scanned(point.x, point.y):
            continue

        if coordinates in attempted:
            continue

        if point.kind not in ("unknown", "biomass"):
            continue

        distance = drone.get_distance_to(
            point.x,
            point.y
        )

        if nearest is None or distance < nearest_distance:
            nearest = point
            nearest_distance = distance

    return nearest, nearest_distance


def is_drone_stalled(drone):

    return drone.status() in (
        "scrambled",
        "stalled_no_battery",
        "stalled_no_oil",
        "stalled_no_route",
        "being_rescued"
    )


def wait_for_docking(drone):

    while drone.current_station() != DRONE_SERVICE_ID:

        if is_drone_stalled(drone):
            drone.set_status(
                "Service station return failed: " + drone.status(),
                "error"
            )
            return False

        sleep(POLL_INTERVAL)

    return True


def monitor_travel(drone, destination_name, arrival_check):

    start_battery = battery_wh(drone)
    previous_battery = start_battery

    total_consumed = 0.0

    while not arrival_check():

        current_battery = battery_wh(drone)

        interval_consumed = max(
            0.0,
            previous_battery - current_battery
        )

        total_consumed += interval_consumed
        previous_battery = current_battery

        drone.set_status(
            destination_name
            + " | Battery: "
            + str(round(current_battery, 2))
            + " Wh | Trip used: "
            + str(round(total_consumed, 2))
            + " Wh"
        )

        if is_drone_stalled(drone):
            drone.set_status(
                "Navigation failed: " + drone.status(),
                "error"
            )
            return False, total_consumed

        if current_battery <= 0:
            drone.set_status(
                "Battery depleted during travel",
                "error"
            )
            return False, total_consumed

        sleep(POLL_INTERVAL)

    final_battery = battery_wh(drone)

    final_interval_consumed = max(
        0.0,
        previous_battery - final_battery
    )

    total_consumed += final_interval_consumed

    drone.set_status(
        destination_name
        + " arrived | Battery: "
        + str(round(final_battery, 2))
        + " Wh | Trip used: "
        + str(round(total_consumed, 2))
        + " Wh"
    )

    return True, total_consumed


def return_to_service(drone):

    drone.set_status(
        "Returning to drone service station"
    )

    if drone.current_station() == DRONE_SERVICE_ID:
        return True

    if drone.throttle() <= 0:
        drone.set_throttle(THROTTLE)

    start_battery = battery_wh(drone)

    action = drone.go_to_station(
        DRONE_SERVICE_ID
    )

    if action.status not in ("ok", "traveling"):
        drone.set_status(
            "Service station route rejected: "
            + action.status,
            "error"
        )
        return False

    arrived, consumed = monitor_travel(
        drone,
        "Returning to service station",
        lambda: drone.current_station() == DRONE_SERVICE_ID
    )

    if not arrived:
        return False

    return_consumption = start_battery - battery_wh(drone)

    drone.set_status(
        "Service return complete | Battery used: "
        + str(round(max(0.0, return_consumption), 2))
        + " Wh"
    )

    return True


def wait_for_charge(drone):

    drone.set_status(
        "Waiting for service station charging"
    )

    while drone.battery.percent() < CHARGE_TARGET:

        if drone.current_station() != DRONE_SERVICE_ID:
            drone.set_status(
                "Drone is no longer docked at service station",
                "error"
            )
            return False

        if is_drone_stalled(drone):
            drone.set_status(
                "Charging interrupted: " + drone.status(),
                "error"
            )
            return False

        sleep(POLL_INTERVAL)

    drone.set_status(
        "Charging complete"
    )

    return True


def prepare_for_flight(drone):

    if drone.current_station() == DRONE_SERVICE_ID:

        if not wait_for_charge(drone):
            return False

    if drone.current_station() != "":
        drone.undock()

    drone.set_throttle(THROTTLE)

    return True


def go_to_target(drone, target_x, target_y):

    drone.set_status(
        "Traveling to biological POI: "
        + str(target_x) + ", " + str(target_y)
    )

    drone.go_to(
        target_x,
        target_y
    )

    arrived, consumed = monitor_travel(
        drone,
        "Traveling to POI "
        + str(target_x) + ", " + str(target_y),
        lambda: drone.get_distance_to(
            target_x,
            target_y
        ) <= ARRIVAL_DISTANCE
    )

    return arrived, consumed


def scan_target(drone, journal, target_x, target_y):

    for attempt in range(MAX_SCAN_RETRIES):

        result = drone.bio_scanner.scan()

        if result.status == "ok":

            scan_data = result.scan

            if scan_data is None:
                drone.set_status(
                    "Scan returned no data",
                    "warn"
                )
                return False

            if journal.has_scanned(target_x, target_y):

                if scan_data.is_empty:
                    drone.set_status(
                        "Biological scan complete: empty tile"
                    )
                else:
                    discovered = []

                    for sample in scan_data.life_forms:
                        discovered.append(sample.type)

                    drone.set_status(
                        "Biological scan complete: "
                        + ", ".join(discovered)
                    )

                return True

            drone.set_status(
                "Scan succeeded but Journal is not updated",
                "warn"
            )
            return False

        if result.status == "busy":
            sleep(POLL_INTERVAL)
            continue

        drone.set_status(
            "Biological scan rejected: " + result.status,
            "warn"
        )
        return False

    drone.set_status(
        "Biological scan retry limit reached",
        "warn"
    )

    return False


def run():

    drone = self
    nocturna = get_component("nocturna")
    journal = get_component("journal")

    attempted = set()

    scanned_count = 0
    failed_count = 0
    total_flight_consumption = 0.0

    drone.set_status(
        "Starting biological POI scan"
    )

    if not prepare_for_flight(drone):
        return

    while True:

        nearest, distance_to_target = find_nearest_poi(
            nocturna,
            journal,
            drone,
            attempted
        )

        if nearest is None:
            drone.set_status(
                "No remaining eligible biological POIs"
            )
            break

        target_x = nearest.x
        target_y = nearest.y

        coordinates = (target_x, target_y)

        drone.set_status(
            "Next POI: "
            + str(target_x) + ", " + str(target_y)
        )

        arrived, consumed = go_to_target(
            drone,
            target_x,
            target_y
        )

        total_flight_consumption += consumed

        if not arrived:

            if drone.battery.percent() <= RETURN_BATTERY_PERCENT:
                drone.set_status(
                    "Return battery threshold reached"
                )
                break

            attempted.add(coordinates)
            failed_count += 1

            drone.set_status(
                "Target navigation failed; skipping",
                "warn"
            )
            continue

        if journal.has_scanned(target_x, target_y):
            scanned_count += 1
            continue

        if scan_target(
            drone,
            journal,
            target_x,
            target_y
        ):
            scanned_count += 1
        else:
            attempted.add(coordinates)
            failed_count += 1

        drone.set_status(
            "Progress: "
            + str(scanned_count)
            + " scanned, "
            + str(failed_count)
            + " skipped"
            + " | Flight used: "
            + str(round(total_flight_consumption, 2))
            + " Wh"
        )

        if drone.battery.percent() <= RETURN_BATTERY_PERCENT:
            drone.set_status(
                "Return battery threshold reached"
            )
            break

    if not return_to_service(drone):
        return

    if not wait_for_charge(drone):
        return

    drone.set_status(
        "Biological scan run complete: "
        + str(scanned_count)
        + " scanned, "
        + str(failed_count)
        + " skipped"
        + " | Outbound flight used: "
        + str(round(total_flight_consumption, 2))
        + " Wh"
    )


run()
