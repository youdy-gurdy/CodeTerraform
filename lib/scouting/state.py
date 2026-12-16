# ==========================================
# SCOUT STATE v1.1
# Persistent sonar and seismic exploration state
# ==========================================

STATE_KEY = "scout.exploration.sonar_results"

HISTORY_FIELDS = (
    "surveyed",
    "blocked",
    "deferred",
    "seismic_attempted",
    "dry",
    "potential"
)


def _create_history():

    return {
        "surveyed": [],
        "blocked": [],
        "deferred": [],
        "seismic_attempted": [],
        "dry": [],
        "potential": []
    }


def _normalize_history(saved_history):

    history = _create_history()

    if not isinstance(saved_history, dict):
        return history

    for field in HISTORY_FIELDS:

        saved_entries = saved_history.get(field, [])

        if not isinstance(saved_entries, (list, tuple)):
            continue

        for entry in saved_entries:

            if isinstance(entry, (list, tuple)):

                normalized = list(entry)

                if normalized not in history[field]:
                    history[field].append(normalized)

    return history


def load_sonar_results(notebook):

    saved_state = notebook.get(STATE_KEY, {})

    histories = {}

    if isinstance(saved_state, dict):

        for tier_name, saved_history in saved_state.items():

            if not isinstance(tier_name, str):
                continue

            histories[tier_name] = _normalize_history(
                saved_history
            )

    return histories


def save_sonar_results(notebook, histories):

    notebook.set(
        STATE_KEY,
        histories
    )


def get_tier_history(histories, sonar_tier):

    tier_name = "sonar_module_" + sonar_tier

    if tier_name not in histories:
        histories[tier_name] = _create_history()

    else:
        histories[tier_name] = _normalize_history(
            histories[tier_name]
        )

    return tier_name, histories[tier_name]


def get_deferred_coordinates(history):

    coordinates = set()

    for entry in history["deferred"]:

        if not isinstance(entry, (list, tuple)):
            continue

        if len(entry) != 2:
            continue

        coordinates.add(
            (entry[0], entry[1])
        )

    return coordinates


def get_seismic_attempted_coordinates(history):

    coordinates = set()

    for entry in history["seismic_attempted"]:

        if not isinstance(entry, (list, tuple)):
            continue

        if len(entry) != 2:
            continue

        coordinates.add(
            (entry[0], entry[1])
        )

    return coordinates
