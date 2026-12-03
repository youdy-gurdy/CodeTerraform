# ==========================================
# SUPPLY DOCK MANAGER
# TRANSFER PLANNER v1.0
#
# DESIGN:
# - Calculate required quantities after shipped and dock cargo.
# - Allocate available stock across registered transfer sources.
# - Reject plans when required stock is insufficient.
# ==========================================

from .inventory import (
    get_available_transfer_sources,
    get_source_item_count
)


def _get_value(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def build_transfer_plan(order, inventory, dock):
    required = _get_value(order, "requires", {}) or {}
    shipped = _get_value(order, "shipped", {}) or {}

    sources = get_available_transfer_sources(inventory)

    plan = []

    for item_id, required_quantity in required.items():
        dock_quantity = dock.count(item_id)

        remaining = max(
            0,
            required_quantity
            - shipped.get(item_id, 0)
            - dock_quantity
        )

        if remaining <= 0:
            continue

        for entry in sources:
            if remaining <= 0:
                break

            available = get_source_item_count(entry, item_id)

            if available <= 0:
                continue

            quantity = min(remaining, available)

            plan.append({
                "source_id": entry["id"],
                "item_id": item_id,
                "quantity": quantity
            })

            remaining -= quantity

        if remaining > 0:
            print("INSUFFICIENT STOCK:", item_id)
            print("MISSING:", remaining)

            return None

    return plan
