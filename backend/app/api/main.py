from fastapi import APIRouter

from app.api.routes import login, private, users, utils, item_category, roles, user_roles, role_claim, Item_sub_category, location, semester, courses, supplier, units, pack_types, unit_aliases, inventory_items, stock, programs, offerings, recipes, order_requests, orders, purchase_orders, consumption, dashboard, course_plans, reports, stock_audits, events
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(utils.router)
api_router.include_router(item_category.router)
api_router.include_router(roles.router)
api_router.include_router(role_claim.router)
api_router.include_router(Item_sub_category.router)
api_router.include_router(user_roles.router)
api_router.include_router(location.router)
api_router.include_router(semester.router)
api_router.include_router(courses.router)
api_router.include_router(course_plans.router)
api_router.include_router(supplier.router)
api_router.include_router(units.router)
api_router.include_router(pack_types.router)
api_router.include_router(unit_aliases.router)
api_router.include_router(inventory_items.router)
api_router.include_router(stock.router)
api_router.include_router(programs.router)
api_router.include_router(offerings.router)
api_router.include_router(recipes.router)
api_router.include_router(order_requests.router)
api_router.include_router(orders.router)
api_router.include_router(purchase_orders.router)
api_router.include_router(consumption.router)
api_router.include_router(dashboard.router)
api_router.include_router(reports.router)
api_router.include_router(stock_audits.router)
api_router.include_router(events.router)

if settings.ENVIRONMENT == "local":
    api_router.include_router(private.router)
