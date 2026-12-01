# ==========================================
# MINING SITE SELECTION v1.0
# Surveyed mineral site search and selection
# ==========================================

def find_nearest_mining_site(pioneer, item_id):
    journal = get_component("journal")

    if journal is None:
        return None

    sites = journal.surveyed_sites("nocturna")
    candidates = []

    for site in sites:
        if site.kind() != "mineral":
            continue

        if not site.surveyed or site.item_id != item_id:
            continue

        distance = pioneer.nav.get_distance_to(site.x, site.y)
        candidates.append((distance, site))

    if not candidates:
        return None

    _, site = min(candidates, key=lambda entry: entry[0])

    return site.x, site.y
