# ==========================================
# SCOUT SURVEY v1.1
# Sonar scanning and seismic oil surveying
# ==========================================

COMPLETED_SCAN_STATUSES = (
    "ok",
    "too_hard",
    "tier_too_low",
    "research_required",
    "wrong_scanner"
)


def _append_unique(entries, entry):

    normalized = list(entry)

    if normalized not in entries:
        entries.append(normalized)
        return True

    return False


def _get_site_kind(site):

    kind = site.kind

    if callable(kind):
        return kind()

    return kind


def _record_survey_result(
    site,
    survey_result,
    tier_history,
    survey_results
):

    survey_results.append(
        (site, survey_result)
    )

    if survey_result.status == "ok":

        _append_unique(
            tier_history["surveyed"],
            [site.id, site.x, site.y]
        )

        return 1, 0

    _append_unique(
        tier_history["blocked"],
        [
            site.x,
            site.y,
            survey_result.status
        ]
    )

    return 0, 1


def scan_and_survey(
    sonar,
    target_x,
    target_y,
    attempted,
    tier_history,
    save_state,
    seismic_mode=False
):

    result = sonar.scan()

    attempted.add((target_x, target_y))

    survey_results = []
    seismic_results = []

    survey_success = 0
    survey_failure = 0

    history_changed = False

    if result.status not in COMPLETED_SCAN_STATUSES:

        return {
            "result": result,
            "survey_results": survey_results,
            "seismic_results": seismic_results,
            "survey_success": survey_success,
            "survey_failure": survey_failure,
            "completed": False,
            "seismic_mode": seismic_mode
        }

    if seismic_mode:

        history_changed |= _append_unique(
            tier_history["seismic_attempted"],
            [target_x, target_y]
        )

    if seismic_mode:

        for site in result.sites:

            if _get_site_kind(site) != "inert":
                continue

            coordinates = (site.x, site.y)

            attempted.add(coordinates)

            history_changed |= _append_unique(
                tier_history["seismic_attempted"],
                [site.x, site.y]
            )

            seismic_status = site.seismic_status

            if seismic_status == "dry":

                history_changed |= _append_unique(
                    tier_history["dry"],
                    [site.x, site.y]
                )

                seismic_results.append(
                    (site, seismic_status, None)
                )

                continue

            if seismic_status == "potential":

                history_changed |= _append_unique(
                    tier_history["potential"],
                    [site.id, site.x, site.y]
                )

                survey_result = sonar.survey(site)

                success, failure = _record_survey_result(
                    site,
                    survey_result,
                    tier_history,
                    survey_results
                )

                survey_success += success
                survey_failure += failure

                seismic_results.append(
                    (site, seismic_status, survey_result)
                )

                history_changed = True

                continue

            seismic_results.append(
                (site, seismic_status, None)
            )

    else:

        for site in result.sites:

            survey_result = sonar.survey(site)

            success, failure = _record_survey_result(
                site,
                survey_result,
                tier_history,
                survey_results
            )

            survey_success += success
            survey_failure += failure

            history_changed = True

    for contact in result.blocked:

        coordinates = (contact.x, contact.y)

        attempted.add(coordinates)

        history_changed |= _append_unique(
            tier_history["blocked"],
            [
                contact.x,
                contact.y,
                contact.reason
            ]
        )

        if contact.reason == "wrong_scanner":

            history_changed |= _append_unique(
                tier_history["deferred"],
                [contact.x, contact.y]
            )

    if history_changed:
        save_state()

    return {
        "result": result,
        "survey_results": survey_results,
        "seismic_results": seismic_results,
        "survey_success": survey_success,
        "survey_failure": survey_failure,
        "completed": True,
        "seismic_mode": seismic_mode
    }
