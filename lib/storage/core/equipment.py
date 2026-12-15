# ==========================================
# STORAGE MANAGER
# EQUIPMENT MASTER v1.1
#
# DESIGN:
# - Discover storage equipment through the registry.
# - Build equipment lists only for requested outposts.
# - Resolve the home outpost through Outpost Network.
# ==========================================

from .registry import get_equipment_types


HOME_OUTPOST_ID = "outpost_home"


def get_outpost_reference(outpost_id):

    if outpost_id == HOME_OUTPOST_ID:

        network = get_component("outpost_network")

        if network is None:
            return None

        return network.home()

    return get_component(outpost_id)


def get_outpost_name(outpost):

    name = getattr(outpost, "name", None)

    if callable(name):
        return name()

    return name


def build_equipment_master(outpost_ids):

    master = []
    equipment_types = get_equipment_types()

    for outpost_id in outpost_ids:

        try:

            outpost = get_outpost_reference(
                outpost_id
            )

            if outpost is None:
                continue

            outpost_name = get_outpost_name(
                outpost
            )

            for equipment_type in equipment_types:

                try:

                    refs = outpost.buildings(
                        equipment_type
                    )

                    for ref in refs:

                        master.append({
                            "id": ref.id,
                            "name": ref.name,
                            "type": ref.type_id,
                            "powered": ref.powered,
                            "position": ref.position,
                            "outpost_id": outpost_id,
                            "outpost_name": outpost_name,
                        })

                except Exception:
                    continue

        except Exception:
            continue

    return master