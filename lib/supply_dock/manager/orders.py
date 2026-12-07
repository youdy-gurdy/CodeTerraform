# ==========================================
# SUPPLY DOCK MANAGER
# ORDER HANDLING v1.2
#
# DESIGN:
# - Discover and prioritize globally available orders.
# - Select orders independently of local inventory.
# - Resolve order details and current status.
# - Detect completed weekly orders after they leave the active list.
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


def select_order(
    orders_api,
    priority_weekly,
    priority_campaign
):
    candidates = collect_candidates(
        orders_api,
        priority_weekly,
        priority_campaign
    )

    for entry in candidates:
        order = entry["order"]

        if not get_order_id(order):
            continue

        print("ORDER SELECTED:", get_order_id(order))
        return order

    return None


def get_campaign_status(orders_api, order_id):
    for order in orders_api.completed_orders():
        if get_order_id(order) == order_id:
            return "completed"

    for order in orders_api.list_orders():
        if get_order_id(order) == order_id:
            return "active"

    return "unknown"


def get_weekly_status(orders_api, order_id):
    for order in orders_api.completed_orders():
        if get_order_id(order) == order_id:
            return "completed"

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
