# ==========================================
# SCOUT EXPLORATION v1.2
# Multi-POI exploration with seismic survey support
# ==========================================

from transport.pioneer.navigation import travel_to, return_to_base

from .state import (
    load_sonar_results,
    save_sonar_results,
    get_tier_history,
    get_deferred_coordinates,
    get_seismic_attempted_coordinates
)

from .survey import scan_and_survey

from .reporting import (
    show_poi_summary,
    report_scan,
    report_target_status,
    report_sortie_progress,
    report_seismic_summary
)


SCAN_MARGIN = 10


def get_point_kind(point):

    kind = point.kind

    if callable(kind):
        return kind()

    return kind


def find_nearest_poi(
    nocturna,
    pioneer,
    attempted,
    seismic_mode=False
):

    points = nocturna.points_of_interest()

    nearest = None
    nearest_distance = None

    for point in points:

        coordinates = (point.x, point.y)

        if coordinates in attempted:
            continue

        if seismic_mode:

            if get_point_kind(point) != "inert":
                continue

        else:

            if point.scanned:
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
            return point.scanned, get_point_kind(point)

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

    histories = load_sonar_results(notebook)

    sonar_tier = sonar.tier()

    tier_name, tier_history = get_tier_history(
        histories,
        sonar_tier
    )

    seismic_mode = (
        str(sonar_tier).lower() == "seismic"
    )

    deferred_contacts = get_deferred_coordinates(
        tier_history
    )

    if seismic_mode:

        attempted = get_seismic_attempted_coordinates(
            tier_history
        )

    else:

        attempted = set(deferred_contacts)

    def save_state():

        save_sonar_results(
            notebook,
            histories
        )

    save_state()

    sonar_range = sonar.range()

    approach_distance = max(
        0,
        sonar_range - SCAN_MARGIN
    )

    print("=== SCOUT AUTO EXPLORATION V1.2 ===")
    print("Return base:", base_x, base_y)

    if seismic_mode:
        print("Mode: Seismic oil exploration")
        print("Target: Inert geological anomalies")
    else:
        print("Mode: Multi-POI exploration")

    print("Sonar history:", tier_name)
    print("Loaded deferred contacts:", len(deferred_contacts))

    print("=== SONAR CONFIGURATION ===")
    print("Sonar range:", sonar_range, "m")
    print("Approach distance:", approach_distance, "m")
    print("Hardness limit:", sonar.hardness_limit())
    print("Survey tier:", sonar_tier)
    print("==============================")

    print("Tier surveyed:", len(tier_history["surveyed"]))
    print("Tier blocked:", len(tier_history["blocked"]))
    print("Tier deferred:", len(tier_history["deferred"]))

    if seismic_mode:
        print("Seismic attempted:", len(tier_history["seismic_attempted"]))
        print("Seismic dry sites:", len(tier_history["dry"]))
        print("Seismic potential sites:", len(tier_history["potential"]))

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
            attempted,
            seismic_mode
        )

        if nearest is None:

            print("No remaining available POIs")

            return_and_charge()

            print("=== EXPLORATION PAUSED ===")

            if seismic_mode:

                report_seismic_summary(tier_history)

            else:

                show_poi_summary(nocturna, journal)

            print(
                "Deferred contacts for this tier:",
                len(tier_history["deferred"])
            )

            break

        target_x = nearest.x
        target_y = nearest.y

        travel_distance = max(
            0,
            distance_to_target - approach_distance
        )

        distance_home = pioneer.nav.get_distance_to(
            base_x,
            base_y
        )

        required = (
            travel_distance + distance_home
        ) * energy_per_meter + reserve

        print("==============================")
        print("Next POI:", target_x, target_y)
        print("Distance to target:", distance_to_target)
        print("Travel distance:", travel_distance)
        print("Approach distance:", approach_distance)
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

        if distance_to_target > approach_distance:

            travel_to(
                pioneer,
                target_x,
                target_y,
                throttle=throttle,
                poll_interval=poll_interval,
                arrival_distance=approach_distance,
                abort_check=check_return_reserve
            )

        else:

            print("Already within sonar range")
            pioneer.nav.brake()

        if emergency:

            return_and_charge()
            continue

        print("Reached scanning position")
        print("Remaining battery:", pioneer.battery.wh())

        scan_data = scan_and_survey(
            sonar,
            target_x,
            target_y,
            attempted,
            tier_history,
            save_state,
            seismic_mode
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
            deferred_contacts
        )

        report_sortie_progress(
            scan_data["survey_success"],
            scan_data["survey_failure"],
            attempted,
            tier_history["deferred"],
            pioneer.battery
        )

        if seismic_mode:

            report_seismic_summary(tier_history)

        else:

            show_poi_summary(nocturna, journal)

        print("Searching for next POI")