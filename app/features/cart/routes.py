from flask import abort, jsonify
from flask_login import current_user

from app.features.cart import cart_bp
from app.features.cart.services import ShoppingCartService

cart_service = ShoppingCartService()


@cart_bp.route("/cart/<int:dataset_id>", methods=["POST"])
def add_to_cart(dataset_id: int):
    user = current_user if current_user.is_authenticated else None
    if not cart_service.add_dataset(dataset_id, user):
        abort(404)
    return jsonify({"message": "Dataset added to cart."}), 200


@cart_bp.route("/cart/<int:dataset_id>", methods=["DELETE"])
def remove_from_cart(dataset_id: int):
    user = current_user if current_user.is_authenticated else None
    cart_service.remove_dataset(dataset_id, user)
    return jsonify({"message": "Dataset removed from cart."}), 200
