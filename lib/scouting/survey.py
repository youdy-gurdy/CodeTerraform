# ==========================================
# SCOUT SURVEY v1.1
# Sonar scanning and target POI verification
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


def scan_and_survey(
    sonar,
    target_x,
    target_y,
    attempted,
    tier_history,
    save_state
):

    result = sonar.scan()

    attempted.add((target_x, target_y))

    survey_results = []
    survey_success = 0
    survey_failure = 0
    history_changed = False

    target_status = "scan_incomplete"
    target_blocked_reason = None
    target_blocked_message = None

    if result.status not in COMPLETED_SCAN_STATUSES:

        return {
            "result": result,
            "survey_results": survey_results,
            "survey_success": survey_success,
            "survey_failure": survey_failure,
            "target_status": target_status,
            "target_blocked_reason": target_blocked_reason,
            "target_blocked_message": target_blocked_message,
            "completed": False
        }

    target_found = False

    for site in result.sites:

        if site.x == target_x and site.y == target_y:
            target_found = True

        survey_result = sonar.survey(site)

        survey_results.append(
            (site, survey_result)
        )

        if survey_result.status == "ok":

            survey_success += 1

            before = len(tier_history["surveyed"])

            _append_unique(
                tier_history["surveyed"],
                [site.id, site.x, site.y]
            )

            if len(tier_history["surveyed"]) != before:
                history_changed = True

        else:

            survey_failure += 1

            before = len(tier_history["blocked"])

            _append_unique(
                tier_history["blocked"],
                [
                    site.x,
                    site.y,
                    survey_result.status
                ]
            )

            if len(tier_history["blocked"]) != before:
                history_changed = True

    target_blocked = False

    for contact in result.blocked:

        coordinates = (contact.x, contact.y)

        attempted.add(coordinates)

        before = len(tier_history["blocked"])

        _append_unique(
            tier_history["blocked"],
            [
                contact.x,
                contact.y,
                contact.reason
            ]
        )

        if len(tier_history["blocked"]) != before:
            history_changed = True

        if coordinates == (target_x, target_y):

            target_blocked = True
            target_blocked_reason = contact.reason
            target_blocked_message = contact.message

        if contact.reason == "wrong_scanner":

            before = len(tier_history["deferred"])

            _append_unique(
                tier_history["deferred"],
                [contact.x, contact.y]
            )

            if len(tier_history["deferred"]) != before:
                history_changed = True

    if target_found:
        target_status = "identified"

    elif target_blocked:
        target_status = "blocked"

    else:
        target_status = "not_returned"

    if history_changed:
        save_state()

    return {
        "result": result,
        "survey_results": survey_results,
        "survey_success": survey_success,
        "survey_failure": survey_failure,
        "target_status": target_status,
        "target_blocked_reason": target_blocked_reason,
        "target_blocked_message": target_blocked_message,
        "completed": True
    }
