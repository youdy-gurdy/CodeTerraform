# ==========================================
# SCOUT SURVEY v1.0
# Sonar scanning and site surveying
# ==========================================

COMPLETED_SCAN_STATUSES = (
    "ok",
    "too_hard",
    "tier_too_low",
    "research_required",
    "wrong_scanner"
)


def scan_and_survey(
    sonar,
    target_x,
    target_y,
    attempted,
    deferred_wrong_scanner,
    save_state
):

    result = sonar.scan()

    attempted.add((target_x, target_y))

    survey_results = []
    survey_success = 0
    survey_failure = 0

    if result.status not in COMPLETED_SCAN_STATUSES:

        return {
            "result": result,
            "survey_results": survey_results,
            "survey_success": survey_success,
            "survey_failure": survey_failure,
            "completed": False
        }

    for site in result.sites:

        survey_result = sonar.survey(site)

        survey_results.append(
            (site, survey_result)
        )

        if survey_result.status == "ok":
            survey_success += 1
        else:
            survey_failure += 1

    for contact in result.blocked:

        coordinates = (contact.x, contact.y)

        attempted.add(coordinates)

        if contact.reason == "wrong_scanner":

            if coordinates not in deferred_wrong_scanner:

                deferred_wrong_scanner.add(coordinates)
                save_state()

    return {
        "result": result,
        "survey_results": survey_results,
        "survey_success": survey_success,
        "survey_failure": survey_failure,
        "completed": True
    }
