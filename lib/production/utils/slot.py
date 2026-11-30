# ==========================================
# PRODUCTION
# SLOT UTILS v1.0
#
# DESIGN:
# - Provide shared slot inventory helpers.
# ==========================================


def slot_stacks(slot):

    try:
        return slot.stacks()

    except Exception:
        return []


def slot_total(slot):

    total = 0

    for stack in slot_stacks(slot):
        total += stack.count

    return total


def slot_item_count(slot, item_id):

    total = 0

    for stack in slot_stacks(slot):

        if stack.id == item_id:
            total += stack.count

    return total


def slot_item_summary(slot):

    summary = {}

    for stack in slot_stacks(slot):

        item_id = stack.id
        count = stack.count

        if count <= 0:
            continue

        summary[item_id] = (
            summary.get(item_id, 0) + count
        )

    return summary