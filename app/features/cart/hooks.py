from flask import session
from flask_login import user_logged_in

from app.features.cart.services import ANONYMOUS_CART_SESSION_KEY, ShoppingCartService


def merge_anonymous_cart_on_login(sender, user, **extra) -> None:
    if ANONYMOUS_CART_SESSION_KEY in session:
        ShoppingCartService().merge_anonymous_cart(user)


user_logged_in.connect(merge_anonymous_cart_on_login, weak=False)
