# ==========================================
# STORAGE MANAGER
# EQUIPMENT MASTER v1.0
#
# DESIGN:
# - Discover storage equipment through the registry.
# - Build a unified equipment list across outposts.
# ==========================================

from .registry import get_equipment_types


def build_equipment_master(outpost_ids):

    master = []
    equipment_types = get_equipment_types()

    for outpost_id in outpost_ids:

        try:
            outpost = get_component(outpost_id)

            if outpost is None:
                continue

            for equipment_type in equipment_types:

                try:
                    refs = outpost.buildings(equipment_type)

                    for ref in refs:
                        master.append({
                            "id": ref.id,
                            "name": ref.name,
                            "type": ref.type_id,
                            "powered": ref.powered,
                            "position": ref.position,
                            "outpost_id": outpost.id,
                            "outpost_name": outpost.name(),
                        })

                except Exception:
                    continue

        except Exception:
            continue

    return master
