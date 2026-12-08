import os
import shutil
import tempfile
import uuid
from zipfile import ZipFile

from flask import abort, jsonify, make_response, render_template, request, send_from_directory
from flask_login import current_user

from app.features.cart import cart_bp
from app.features.cart.services import ShoppingCartService
from app.features.dataset.services import DataSetService, DSDownloadRecordService, SizeService
from app.features.hubfile.services import HubfileDownloadRecordService

cart_service = ShoppingCartService()
dataset_service = DataSetService()
dataset_download_record_service = DSDownloadRecordService()
hubfile_download_record_service = HubfileDownloadRecordService()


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
    total_size = sum(dataset.get_file_total_size() for dataset in datasets)
    return render_template(
        "cart/index.html",
        datasets=datasets,
        total_size_for_human=SizeService().get_human_readable_size(total_size),
    )


@cart_bp.route("/cart/download", methods=["GET"])
def download_cart():
    datasets = cart_service.get_datasets(_current_cart_user())
    tmp_dir = tempfile.mkdtemp()
    zip_name = "datasets.zip"
    zip_path = os.path.join(tmp_dir, zip_name)

    cookie = request.cookies.get("file_download_cookie") or str(uuid.uuid4())
    with ZipFile(zip_path, "w") as archive:
        for dataset in datasets:
            dataset_tmp_dir, dataset_zip_name = dataset_service.build_download_archive(dataset)
            dataset_zip_path = os.path.join(dataset_tmp_dir, dataset_zip_name)
            try:
                with ZipFile(dataset_zip_path, "r") as dataset_archive:
                    for member in dataset_archive.infolist():
                        archive.writestr(member, dataset_archive.read(member.filename))
            finally:
                shutil.rmtree(dataset_tmp_dir)

            dataset_download_record_service.record_download(current_user, dataset.id, cookie)

            for hubfile in dataset.files():
                hubfile_download_record_service.record_download(current_user, hubfile.id, cookie)

    response = make_response(send_from_directory(tmp_dir, zip_name, as_attachment=True, mimetype="application/zip"))
    if not request.cookies.get("file_download_cookie"):
        response.set_cookie("file_download_cookie", cookie, max_age=60 * 60 * 24 * 365 * 2)
    return response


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
