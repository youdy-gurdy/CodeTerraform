# ==========================================
# SCOUT REPORTING v1.1
# Exploration and seismic survey reporting
# ==========================================


def show_poi_summary(nocturna, journal):

    points = nocturna.points_of_interest()

    total = len(points)
    scanned = 0

    for point in points:
        if point.scanned:
            scanned += 1

    print("POI total:", total)
    print("POI scanned:", scanned)
    print("POI remaining:", total - scanned)

    sites = journal.discovered_sites("nocturna")
    surveyed = journal.surveyed_sites("nocturna")

    print("Discovered sites:", len(sites))
    print("Surveyed sites:", len(surveyed))


def report_scan(scan_data):

    result = scan_data["result"]

    print("Scan:", result.status, result.message)

    if not scan_data["completed"]:
        print("Scan did not complete")
        print("Status:", result.status)
        return

    if scan_data["seismic_mode"]:

        print("Identified inert sites:", len(scan_data["seismic_results"]))

        for site, seismic_status, survey_result in scan_data["seismic_results"]:

            print(
                "Inert site:",
                site.id,
                site.x,
                site.y
            )

            print(
                "Seismic status:",
                seismic_status
            )

            if seismic_status == "dry":

                print("No deep oil deposit")

            elif seismic_status == "potential":

                if survey_result is not None:

                    print(
                        "Deep oil survey:",
                        survey_result.status,
                        survey_result.message
                    )

            else:

                print("Seismic status is unknown")

        print("Blocked contacts:", len(result.blocked))

        for contact in result.blocked:

            print(
                "Blocked contact:",
                contact.x,
                contact.y,
                "Reason:",
                contact.reason,
                contact.message
            )

        return

    print("Identified sites:", len(result.sites))

    for site, survey_result in scan_data["survey_results"]:

        print(
            "Detected site:",
            site.id,
            site.x,
            site.y
        )

        print(
            "Survey:",
            site.id,
            survey_result.status,
            survey_result.message
        )

    print("Blocked contacts:", len(result.blocked))

    for contact in result.blocked:

        if contact.reason == "wrong_scanner":

            print(
                "Deferred: different scanner required",
                contact.x,
                contact.y,
                contact.reason,
                contact.message
            )

        else:

            print(
                "Blocked contact:",
                contact.x,
                contact.y,
                "Reason:",
                contact.reason,
                contact.message
            )


def report_target_status(
    target_x,
    target_y,
    target_scanned,
    target_kind,
    deferred_contacts
):

    print("=== TARGET POI STATUS ===")
    print("Coordinates:", target_x, target_y)
    print("Scanned:", target_scanned)
    print("Kind:", target_kind)

    coordinates = (target_x, target_y)

    if target_scanned is True:

        print("Target POI successfully classified")

    elif target_scanned is False:

        if coordinates in deferred_contacts:

            print("Target POI deferred")
            print("A different scanner type is required")
            print("Category remains unknown")

        else:

            print("Target POI remains unidentified")
            print("May be retried after script restart")

    else:

        print("Target POI not found in current POI list")


def report_sortie_progress(
    survey_success,
    survey_failure,
    attempted,
    deferred_contacts,
    battery
):

    print("=== SORTIE PROGRESS ===")
    print("Survey successes:", survey_success)
    print("Survey failures:", survey_failure)
    print("Attempted coordinates:", len(attempted))
    print(
        "Persisted deferred contacts:",
        len(deferred_contacts)
    )
    print("Remaining battery:", battery.wh())


def report_seismic_summary(tier_history):

    print("=== SEISMIC EXPLORATION SUMMARY ===")

    print(
        "Attempted sites:",
        len(tier_history["seismic_attempted"])
    )

    print(
        "Dry sites:",
        len(tier_history["dry"])
    )

    print(
        "Potential sites:",
        len(tier_history["potential"])
    )

    print(
        "Successfully surveyed sites:",
        len(tier_history["surveyed"])
    )

    print(
        "Blocked surveys:",
        len(tier_history["blocked"])
    )
