from flask import abort, jsonify, render_template
from flask_login import current_user

from app.features.cart import cart_bp
from app.features.cart.services import ShoppingCartService

cart_service = ShoppingCartService()


def _current_cart_user():
    return current_user if current_user.is_authenticated else None


def _cart_state(message: str, dataset_id: int, in_cart: bool):
    """JSON answer of the add/remove actions: what changed and the counter to show."""
    return jsonify(
        {
            "message": message,
            "dataset_id": dataset_id,
            "in_cart": in_cart,
            "count": cart_service.count(_current_cart_user()),
        }
    )


@cart_bp.route("/cart", methods=["GET"])
def view_cart():
    datasets = cart_service.get_datasets(_current_cart_user())
    return render_template("cart/index.html", datasets=datasets)


@cart_bp.route("/cart/items", methods=["GET"])
def list_cart_items():
    dataset_ids = cart_service.get_dataset_ids(_current_cart_user())
    return jsonify({"dataset_ids": dataset_ids, "count": len(dataset_ids)})


@cart_bp.route("/cart/<int:dataset_id>", methods=["POST"])
def add_to_cart(dataset_id: int):
    if not cart_service.add_dataset(dataset_id, _current_cart_user()):
        abort(404)
    return _cart_state("Dataset added to cart.", dataset_id, True), 200


@cart_bp.route("/cart/<int:dataset_id>", methods=["DELETE"])
def remove_from_cart(dataset_id: int):
    cart_service.remove_dataset(dataset_id, _current_cart_user())
    return _cart_state("Dataset removed from cart.", dataset_id, False), 200
