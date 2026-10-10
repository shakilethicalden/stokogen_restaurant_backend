PLAN_LIMIT_TYPES = (
    ("products", "Products"),
    ("branches", "Branches"),
    ("tables", "Tables"),
    ("employees", "Employees"),
    ("customers", "Customers"),
    ("suppliers", "Suppliers"),
    ("purchase_orders", "Purchase Orders"),
    ("sales", "Sales"),
)


DEFAULT_PLAN_LIMITS = PLAN_LIMIT_TYPES
PLAN_LIMIT_LABELS = dict(PLAN_LIMIT_TYPES)


def get_plan_limit(plan, code):
    if not plan:
        return None

    limit = plan.limits.filter(code=code).first()
    if limit:
        return limit.limit_value

    return None