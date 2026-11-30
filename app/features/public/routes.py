import logging
from typing import Optional

from flask import render_template, request

from app.features.dataset.services import DataSetService
from app.features.featuremodel.services import FeatureModelService
from app.features.public import public_bp

logger = logging.getLogger(__name__)

dataset_service = DataSetService()
feature_model_service = FeatureModelService()

DEFAULT_TRENDING_METRIC = "downloads"
DEFAULT_TRENDING_PERIOD = "week"
HOMEPAGE_TRENDING_LIMIT = 3


def _resolve_trending_params(raw_metric: Optional[str], raw_period: Optional[str]) -> tuple[str, str]:
    metric = (raw_metric or "").strip().lower()
    if metric not in DataSetService.TRENDING_METRICS:
        metric = DEFAULT_TRENDING_METRIC

    period = (raw_period or "").strip().lower()
    if period not in DataSetService.TRENDING_PERIOD_DAYS:
        period = DEFAULT_TRENDING_PERIOD

    return metric, period


@public_bp.route("/")
def index():
    logger.info("Access index")
    trending_metric, trending_period = _resolve_trending_params(
        request.args.get("trending_metric"),
        request.args.get("trending_period"),
    )
    trending_datasets = dataset_service.get_trending_datasets(
        metric=trending_metric,
        period=trending_period,
        limit=HOMEPAGE_TRENDING_LIMIT,
    )
    return render_template(
        "public/index.html",
        datasets=dataset_service.latest_synchronized(),
        datasets_counter=dataset_service.count_synchronized_datasets(),
        feature_models_counter=feature_model_service.count_feature_models(),
        total_dataset_downloads=dataset_service.total_dataset_downloads(),
        total_feature_model_downloads=feature_model_service.total_feature_model_downloads(),
        total_dataset_views=dataset_service.total_dataset_views(),
        total_feature_model_views=feature_model_service.total_feature_model_views(),
        trending_datasets=trending_datasets,
        trending_metric=trending_metric,
        trending_period=trending_period,
    )

