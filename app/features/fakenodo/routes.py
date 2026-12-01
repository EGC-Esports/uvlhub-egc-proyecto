from flask import jsonify

from app.features.fakenodo import fakenodo_bp
from app.features.fakenodo.services import FakenodoService

fakenodo_service = FakenodoService()

# Same path as the Zenodo API, under the /fakenodo prefix of the blueprint.
DEPOSITIONS_PATH = "/api/deposit/depositions"


@fakenodo_bp.route(DEPOSITIONS_PATH, methods=["GET"])
def list_depositions():
    return jsonify(fakenodo_service.get_all_depositions()), 200
