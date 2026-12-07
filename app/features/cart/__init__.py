import logging

from flask import Flask
from flask_login import current_user
from splent_framework.assets.asset_registry import register_asset
from splent_framework.blueprints.base_blueprint import BaseBlueprint
from splent_framework.nav.nav_registry import register_nav_item
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

cart_bp = BaseBlueprint("cart", __name__, template_folder="templates")


def cart_template_context() -> dict:
    """Cart state every page needs: the navigation counter and the add/remove buttons.

    The base template checks ``cart_count is defined``, so dropping the feature
    from [tool.splent] also drops the counter instead of breaking the page. For
    the same reason a database error leaves the variables undefined: the error
    pages extend the base template too, and must render without the cart.
    """
    from app.features.cart.services import ShoppingCartService

    user = current_user if current_user.is_authenticated else None
    try:
        dataset_ids = ShoppingCartService().get_dataset_ids(user)
    except SQLAlchemyError:
        logger.exception("Could not read the cart for the page")
        return {}
    return {"cart_count": len(dataset_ids), "cart_dataset_ids": dataset_ids}


def init_feature(app: Flask) -> None:
    """Declare the cart's script, its navigation entry and the cart state for templates."""
    register_asset("js", "cart.assets", subfolder="js", filename="scripts.js")
    register_nav_item("cart", "Cart", "/cart", order=25, icon="shopping-cart")
    app.context_processor(cart_template_context)
