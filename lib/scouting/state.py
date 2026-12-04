# ==========================================
# SCOUT STATE v1.0
# Persistent exploration state
# ==========================================

STATE_KEY = "scout.exploration.deferred_contacts"


def load_deferred_contacts(notebook):

    saved_state = notebook.get(STATE_KEY, {})

    deferred_wrong_scanner = set()

    if isinstance(saved_state, dict):

        saved_contacts = saved_state.get("wrong_scanner", [])

        for coordinates in saved_contacts:

            if isinstance(coordinates, (list, tuple)) and len(coordinates) == 2:
                deferred_wrong_scanner.add(
                    (coordinates[0], coordinates[1])
                )

    return deferred_wrong_scanner


def save_deferred_contacts(notebook, deferred_wrong_scanner):

    notebook.set(
        STATE_KEY,
        {
            "wrong_scanner": [
                [x, y]
                for x, y in sorted(deferred_wrong_scanner)
            ]
        }
    )
