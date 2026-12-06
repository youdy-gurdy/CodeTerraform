# ==========================================
# SUPPLY DOCK MANAGER
# TRANSFER PLANNER v1.2
#
# DESIGN:
# - Calculate remaining quantities after shipped and all dock cargo.
# - Allocate exact item variants across local transfer sources.
# - Build partial plans from local stock.
# ==========================================

from .inventory import (
    get_available_transfer_sources,
    get_source_item_count,
    get_source_item_properties
)


def _get_value(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def build_transfer_plan(
    order,
    inventory,
    dock,
    aggregate_dock_cargo=None
):
    required = _get_value(order, "requires", {}) or {}
    shipped = _get_value(order, "shipped", {}) or {}

    if aggregate_dock_cargo is None:
        aggregate_dock_cargo = {}

        for item_id in required:
            aggregate_dock_cargo[item_id] = dock.count(item_id)

    sources = get_available_transfer_sources(inventory)

    plan = []

    for item_id, required_quantity in required.items():

        shipped_quantity = shipped.get(item_id, 0)
        dock_quantity = aggregate_dock_cargo.get(item_id, 0)

        if not isinstance(required_quantity, int):
            continue

        if not isinstance(shipped_quantity, int):
            shipped_quantity = 0

        if not isinstance(dock_quantity, int):
            dock_quantity = 0

        remaining = max(
            0,
            required_quantity
            - shipped_quantity
            - dock_quantity
        )

        if remaining <= 0:
            continue

        variants = get_source_item_properties(
            sources,
            item_id
        )

        for properties in variants:
            if remaining <= 0:
                break

            for entry in sources:
                if remaining <= 0:
                    break

                available = get_source_item_count(
                    entry,
                    item_id,
                    properties
                )

                if available <= 0:
                    continue

                quantity = min(remaining, available)

                plan.append({
                    "source_id": entry["id"],
                    "item_id": item_id,
                    "properties": properties,
                    "quantity": quantity
                })

                remaining -= quantity

    return plan
