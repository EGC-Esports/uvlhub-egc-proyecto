from flask import jsonify, request

from app.features.fakenodo import fakenodo_bp
from app.features.fakenodo.services import (
    DepositionFileNotFoundError,
    DepositionNotFoundError,
    FakenodoService,
    InvalidDepositionDataError,
    InvalidDepositionStateError,
    InvalidFileUploadError,
)

fakenodo_service = FakenodoService()

# Same path as the Zenodo API, under the /fakenodo prefix of the blueprint.
DEPOSITIONS_PATH = "/api/deposit/depositions"


def _error_response(status: int, message: str):
    return jsonify({"status": status, "message": message}), status


@fakenodo_bp.route(DEPOSITIONS_PATH, methods=["GET"])
def list_depositions():
    return jsonify(fakenodo_service.get_all_depositions()), 200


@fakenodo_bp.route(DEPOSITIONS_PATH, methods=["POST"])
def create_deposition():
    raw_body = request.get_data()
    payload = request.get_json(silent=True)
    if raw_body.strip() and payload is None:
        return _error_response(400, "Invalid JSON payload.")

    try:
        deposition = fakenodo_service.create_deposition(payload, base_url=request.base_url)
    except InvalidDepositionDataError as exc:
        return _error_response(400, str(exc))

    return jsonify(deposition), 201


@fakenodo_bp.route(f"{DEPOSITIONS_PATH}/<int:deposition_id>", methods=["GET"])
def get_deposition(deposition_id: int):
    try:
        deposition = fakenodo_service.get_deposition(deposition_id)
    except DepositionNotFoundError as exc:
        return _error_response(404, str(exc))

    return jsonify(deposition), 200


@fakenodo_bp.route(f"{DEPOSITIONS_PATH}/<int:deposition_id>", methods=["DELETE"])
def delete_deposition(deposition_id: int):
    try:
        fakenodo_service.delete_deposition(deposition_id)
    except DepositionNotFoundError as exc:
        return _error_response(404, str(exc))

    return "", 204


@fakenodo_bp.route(f"{DEPOSITIONS_PATH}/<int:deposition_id>/files", methods=["POST"])
def upload_deposition_file(deposition_id: int):
    uploaded_file = request.files.get("file")
    form_name = (request.form.get("name") or "").strip()
    filename = form_name or (uploaded_file.filename if uploaded_file is not None else "")
    content = uploaded_file.read() if uploaded_file is not None else None

    try:
        file_entry = fakenodo_service.upload_file(deposition_id, filename=filename, content=content)
    except DepositionNotFoundError as exc:
        return _error_response(404, str(exc))
    except (InvalidFileUploadError, InvalidDepositionStateError) as exc:
        return _error_response(400, str(exc))

    return jsonify(file_entry), 201


# --------------------------------------------------------------------------
# Publication, DOI and versioning (WI-2.3, #16). Status codes as in Zenodo.
# --------------------------------------------------------------------------


@fakenodo_bp.route(f"{DEPOSITIONS_PATH}/<int:deposition_id>", methods=["PUT"])
def update_deposition(deposition_id: int):
    payload = request.get_json(silent=True)
    try:
        deposition = fakenodo_service.update_metadata(deposition_id, payload)
    except DepositionNotFoundError as exc:
        return _error_response(404, str(exc))
    except (InvalidDepositionDataError, InvalidDepositionStateError) as exc:
        return _error_response(400, str(exc))

    return jsonify(deposition), 200


@fakenodo_bp.route(f"{DEPOSITIONS_PATH}/<int:deposition_id>/files/<file_id>", methods=["DELETE"])
def delete_deposition_file(deposition_id: int, file_id: str):
    try:
        fakenodo_service.delete_file(deposition_id, file_id)
    except (DepositionNotFoundError, DepositionFileNotFoundError) as exc:
        return _error_response(404, str(exc))
    except InvalidDepositionStateError as exc:
        return _error_response(400, str(exc))

    return "", 204


@fakenodo_bp.route(f"{DEPOSITIONS_PATH}/<int:deposition_id>/actions/publish", methods=["POST"])
def publish_deposition(deposition_id: int):
    try:
        deposition = fakenodo_service.publish_deposition(deposition_id)
    except DepositionNotFoundError as exc:
        return _error_response(404, str(exc))
    except InvalidDepositionStateError as exc:
        return _error_response(400, str(exc))

    return jsonify(deposition), 202


@fakenodo_bp.route(f"{DEPOSITIONS_PATH}/<int:deposition_id>/actions/edit", methods=["POST"])
def edit_deposition(deposition_id: int):
    try:
        deposition = fakenodo_service.edit_deposition(deposition_id)
    except DepositionNotFoundError as exc:
        return _error_response(404, str(exc))
    except InvalidDepositionStateError as exc:
        return _error_response(400, str(exc))

    return jsonify(deposition), 201


@fakenodo_bp.route(f"{DEPOSITIONS_PATH}/<int:deposition_id>/actions/newversion", methods=["POST"])
def new_version(deposition_id: int):
    try:
        deposition = fakenodo_service.new_version(deposition_id)
    except DepositionNotFoundError as exc:
        return _error_response(404, str(exc))
    except InvalidDepositionStateError as exc:
        return _error_response(400, str(exc))

    return jsonify(deposition), 201
