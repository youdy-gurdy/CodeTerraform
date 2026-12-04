# ==========================================
# SCOUT EXPLORATION v1.0
# Multi-POI exploration orchestration
# ==========================================

from vehicle.navigation import travel_to, return_to_base

from .state import (
    load_deferred_contacts,
    save_deferred_contacts
)

from .survey import scan_and_survey

from .reporting import (
    show_poi_summary,
    report_scan,
    report_target_status,
    report_sortie_progress
)


def find_nearest_poi(nocturna, pioneer, attempted):

    points = nocturna.points_of_interest()

    nearest = None
    nearest_distance = None

    for point in points:

        if point.scanned:
            continue

        coordinates = (point.x, point.y)

        if coordinates in attempted:
            continue

        distance = pioneer.nav.get_distance_to(
            point.x,
            point.y
        )

        if nearest is None or distance < nearest_distance:
            nearest = point
            nearest_distance = distance

    return nearest, nearest_distance


def get_poi_status(nocturna, x, y):

    for point in nocturna.points_of_interest():

        if point.x == x and point.y == y:
            return point.scanned, point.kind

    return None, None


def run(
    pioneer,
    sonar,
    nocturna,
    journal,
    notebook,
    charger,
    base_x,
    base_y,
    throttle,
    poll_interval,
    energy_per_meter,
    reserve
):

    deferred_wrong_scanner = load_deferred_contacts(notebook)

    attempted = set(deferred_wrong_scanner)

    def save_state():
        save_deferred_contacts(
            notebook,
            deferred_wrong_scanner
        )

    print("=== SCOUT AUTO EXPLORATION V1.0 ===")
    print("Return base:", base_x, base_y)
    print("Mode: Multi-POI exploration")
    print("Loaded deferred contacts:", len(deferred_wrong_scanner))

    print("=== SONAR CONFIGURATION ===")
    print("Sonar range:", sonar.range(), "m")
    print("Hardness limit:", sonar.hardness_limit())
    print("Survey tier:", sonar.tier())

    def return_and_charge():

        print("=== RETURNING TO HOME ===")

        return_to_base(
            pioneer,
            base_x,
            base_y,
            throttle=throttle,
            poll_interval=poll_interval
        )

        print("Arrived at home")
        print("Starting recharge")

        pioneer.dock(charger)

        while pioneer.battery.wh() < pioneer.battery.capacity():
            sleep(5)

        print(
            "Recharge complete:",
            pioneer.battery.wh(),
            "/",
            pioneer.battery.capacity()
        )

    while True:

        nearest, distance_to_target = find_nearest_poi(
            nocturna,
            pioneer,
            attempted
        )

        if nearest is None:

            print("No remaining available POIs")

            return_and_charge()

            print("=== EXPLORATION PAUSED ===")
            show_poi_summary(nocturna, journal)

            print(
                "Deferred unsupported scanner contacts:",
                len(deferred_wrong_scanner)
            )

            break

        target_x = nearest.x
        target_y = nearest.y

        distance_home = pioneer.nav.get_distance_to(
            base_x,
            base_y
        )

        required = (
            distance_to_target + distance_home
        ) * energy_per_meter + reserve

        print("==============================")
        print("Next POI:", target_x, target_y)
        print("Distance to target:", distance_to_target)
        print("Distance to home:", distance_home)
        print("Battery:", pioneer.battery.wh())
        print("Estimated required energy:", required)

        if pioneer.battery.wh() <= required:

            print("Insufficient energy for next POI")
            print("Returning for recharge")

            return_and_charge()
            continue

        print("Starting travel")

        emergency = False

        def check_return_reserve():

            nonlocal emergency

            remaining = (
                pioneer.nav.get_distance_to(base_x, base_y)
                * energy_per_meter
                + reserve
            )

            if pioneer.battery.wh() <= remaining:

                print("Return reserve reached")
                emergency = True
                return True

            return False

        travel_to(
            pioneer,
            target_x,
            target_y,
            throttle=throttle,
            poll_interval=poll_interval,
            abort_check=check_return_reserve
        )

        if emergency:

            return_and_charge()
            continue

        print("Arrived:", target_x, target_y)
        print("Remaining battery:", pioneer.battery.wh())

        scan_data = scan_and_survey(
            sonar,
            target_x,
            target_y,
            attempted,
            deferred_wrong_scanner,
            save_state
        )

        report_scan(scan_data)

        target_scanned, target_kind = get_poi_status(
            nocturna,
            target_x,
            target_y
        )

        report_target_status(
            target_x,
            target_y,
            target_scanned,
            target_kind,
            deferred_wrong_scanner
        )

        report_sortie_progress(
            scan_data["survey_success"],
            scan_data["survey_failure"],
            attempted,
            deferred_wrong_scanner,
            pioneer.battery
        )

        show_poi_summary(nocturna, journal)

        print("Searching for next POI")
