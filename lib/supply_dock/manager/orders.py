# ==========================================
# SUPPLY DOCK MANAGER
# ORDER HANDLING v1.0
#
# DESIGN:
# - Discover and prioritize available orders.
# - Resolve order details and current status.
# - Keep order selection independent of dock execution.
# ==========================================

def get_value(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def get_order_id(order):
    return get_value(order, "id")


def collect_candidates(orders_api, priority_weekly, priority_campaign):
    candidates = []

    for order in orders_api.list_weekly_orders():
        if get_value(order, "kind") != "weekly":
            continue

        if get_value(order, "status") == "completed":
            continue

        candidates.append({
            "order": order,
            "priority": priority_weekly
        })

    for order in orders_api.list_orders():
        if get_value(order, "kind") != "campaign":
            continue

        candidates.append({
            "order": order,
            "priority": priority_campaign
        })

    candidates.sort(
        key=lambda entry: (
            entry["priority"],
            -get_value(entry["order"], "reward_credits", 0)
        )
    )

    return candidates


def find_order(orders_api, order_id):
    for order in orders_api.list_weekly_orders():
        if get_order_id(order) == order_id:
            return order

    for order in orders_api.list_orders():
        if get_order_id(order) == order_id:
            return order

    for order in orders_api.completed_orders():
        if get_order_id(order) == order_id:
            return order

    return None


def select_order(orders_api, inventory, dock, priority_weekly,
                 priority_campaign, build_transfer_plan):
    candidates = collect_candidates(
        orders_api,
        priority_weekly,
        priority_campaign
    )

    print("AVAILABLE CANDIDATES:", len(candidates))

    for entry in candidates:
        order = entry["order"]
        order_id = get_order_id(order)

        if not order_id:
            continue

        plan = build_transfer_plan(
            order,
            inventory,
            dock
        )

        if plan is None:
            print("ORDER SKIPPED:", order_id)
            continue

        print("ORDER SELECTED:", order_id)
        print("TRANSFER PLAN:", plan)

        return order, plan

    return None, None


def get_campaign_status(orders_api, order_id):
    for order in orders_api.completed_orders():
        if get_order_id(order) == order_id:
            return "completed"

    for order in orders_api.list_orders():
        if get_order_id(order) == order_id:
            return "active"

    return "unknown"


def get_weekly_status(orders_api, order_id):
    for order in orders_api.list_weekly_orders():
        if get_order_id(order) == order_id:
            if get_value(order, "status") == "completed":
                return "completed"

            return "active"

    return "expired"


def get_order_status(orders_api, order_id, order_kind):
    if order_kind == "campaign":
        return get_campaign_status(orders_api, order_id)

    if order_kind == "weekly":
        return get_weekly_status(orders_api, order_id)

    return "unknown"
