"""fakenodo: a fictitious Zenodo for development and testing.

It answers the subset of the Zenodo deposit API that ``ZenodoService`` calls, so
uvlhub can be developed without a token, without internet and without publishing
anything for real. It is only declared in ``features_dev`` (see DEC-006): there
is no switch in the code, pointing ``ZENODO_API_URL`` at it is enough.
"""

from splent_framework.blueprints.base_blueprint import BaseBlueprint

fakenodo_bp = BaseBlueprint("fakenodo", __name__, url_prefix="/fakenodo")
