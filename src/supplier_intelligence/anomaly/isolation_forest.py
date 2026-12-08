"""
ProcuraX | ST2-SUP-001 Unsupervised Scikit-Learn Isolation Forest Detector
Fits strictly on unlabeled numeric + categorical feature vectors, tracks feature
schema hash, persists versioned artifacts via joblib + metadata, and validates
schema compatibility before inference.
"""
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import joblib
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.supplier_intelligence.errors import ModelArtifactError
from src.supplier_intelligence.models import (
    IsolationForestDetectionResult,
    TransactionFeatureVector,
)

MODEL_NUMERIC_FEATURES: Tuple[str, ...] = (
    "log_unit_price",
    "log_quantity",
    "rel_dev_sku_median",
    "rel_dev_category_median",
    "supplier_rel_dev_sku",
    "sku_hist_volatility_cv",
    "sku_price_percentile",
    "supplier_hist_txn_count",
    "supplier_hist_avg_abs_price_dev",
    "supplier_hist_price_volatility",
)

MODEL_CATEGORICAL_FEATURES: Tuple[str, ...] = (
    "product_category",
    "currency",
    "unit_of_measure",
)


def compute_feature_schema_hash(
    numeric_cols: Sequence[str], categorical_cols: Sequence[str]
) -> str:
    payload = json.dumps(
        {"numeric": list(numeric_cols), "categorical": list(categorical_cols)},
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _vectors_to_object_matrix(
    vectors: Sequence[TransactionFeatureVector],
    numeric_cols: Sequence[str],
    categorical_cols: Sequence[str],
) -> Tuple[np.ndarray, List[List[str]]]:
    """
    Converts TransactionFeatureVector instances into a mixed numpy object array
    using explicit index slicing so scikit-learn ColumnTransformer operates deterministically
    without requiring pandas. Also records missing numeric column names per row.
    """
    rows: List[List[Any]] = []
    missing_per_row: List[List[str]] = []

    for vec in vectors:
        for col in numeric_cols:
            if col not in vec.numeric_features:
                raise ModelArtifactError(
                    f"Feature schema mismatch on '{vec.transaction_id}': missing numeric feature '{col}'."
                )
        for col in categorical_cols:
            if col not in vec.categorical_features:
                raise ModelArtifactError(
                    f"Feature schema mismatch on '{vec.transaction_id}': missing categorical feature '{col}'."
                )

        row: List[Any] = []
        missing_cols: List[str] = []
        for col in numeric_cols:
            val = vec.numeric_features[col]
            if val is None or (isinstance(val, float) and (np.isnan(val) or np.isinf(val))):
                row.append(np.nan)
                missing_cols.append(col)
            else:
                row.append(float(val))
        for col in categorical_cols:
            row.append(str(vec.categorical_features[col]))
        rows.append(row)
        missing_per_row.append(missing_cols)

    return np.array(rows, dtype=object), missing_per_row


class IsolationForestDetector:
    """
    Reproducible scikit-learn Isolation Forest anomaly detector with separated
    unsupervised training, feature compatibility checks, and versioned persistence.
    """

    def __init__(
        self,
        *,
        n_estimators: int = 150,
        contamination: float | str = 0.12,
        random_state: int = 42,
        model_version: str = "iforest-v1.0.0",
        numeric_features: Tuple[str, ...] = MODEL_NUMERIC_FEATURES,
        categorical_features: Tuple[str, ...] = MODEL_CATEGORICAL_FEATURES,
    ) -> None:
        self.n_estimators = n_estimators
        self.contamination = contamination
        self.random_state = random_state
        self.model_version = model_version
        self.numeric_features = numeric_features
        self.categorical_features = categorical_features
        self.feature_schema_hash = compute_feature_schema_hash(
            numeric_features, categorical_features
        )
        self._pipeline: Optional[Pipeline] = None
        self._score_min: Optional[float] = None
        self._score_max: Optional[float] = None
        self._train_medians: Dict[str, float] = {}
        self._train_scales: Dict[str, float] = {}
        self._train_sample_count: int = 0

    @property
    def is_fitted(self) -> bool:
        return self._pipeline is not None

    def fit(self, train_vectors: Sequence[TransactionFeatureVector]) -> "IsolationForestDetector":
        """
        Fits preprocessing (median imputer + StandardScaler + OneHotEncoder) and
        IsolationForest strictly on unlabeled training vectors.
        """
        if len(train_vectors) < 10:
            raise ModelArtifactError(
                f"IsolationForestDetector requires at least 10 training samples, got {len(train_vectors)}."
            )

        matrix, _ = _vectors_to_object_matrix(
            train_vectors, self.numeric_features, self.categorical_features
        )
        num_idx = list(range(len(self.numeric_features)))
        cat_idx = list(
            range(
                len(self.numeric_features),
                len(self.numeric_features) + len(self.categorical_features),
            )
        )

        num_pipe = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
            ]
        )
        cat_pipe = OneHotEncoder(handle_unknown="ignore", sparse_output=False)

        preprocessor = ColumnTransformer(
            transformers=[
                ("num", num_pipe, num_idx),
                ("cat", cat_pipe, cat_idx),
            ]
        )
        model = IsolationForest(
            n_estimators=self.n_estimators,
            contamination=self.contamination,
            random_state=self.random_state,
            n_jobs=1,
        )
        pipeline = Pipeline([("preprocess", preprocessor), ("model", model)])
        pipeline.fit(matrix)

        scores = pipeline.decision_function(matrix)
        self._pipeline = pipeline
        self._score_min = float(np.min(scores))
        self._score_max = float(np.max(scores))
        self._train_sample_count = len(train_vectors)

        # Store numeric imputer medians & scaler scales for transparent feature attribution
        fitted_num_pipe = preprocessor.named_transformers_["num"]
        medians = fitted_num_pipe.named_steps["imputer"].statistics_
        scales = fitted_num_pipe.named_steps["scaler"].scale_
        self._train_medians = {
            col: float(medians[i]) for i, col in enumerate(self.numeric_features)
        }
        self._train_scales = {
            col: float(scales[i]) if float(scales[i]) > 1e-12 else 1.0
            for i, col in enumerate(self.numeric_features)
        }
        return self

    def predict(self, vector: TransactionFeatureVector) -> IsolationForestDetectionResult:
        return self.predict_batch([vector])[0]

    def predict_batch(
        self, vectors: Sequence[TransactionFeatureVector]
    ) -> List[IsolationForestDetectionResult]:
        if self._pipeline is None:
            raise ModelArtifactError(
                "IsolationForestDetector must be fitted or loaded before calling predict."
            )
        if not vectors:
            return []

        matrix, missing_per_row = _vectors_to_object_matrix(
            vectors, self.numeric_features, self.categorical_features
        )
        preds = self._pipeline.predict(matrix)
        raw_scores = self._pipeline.decision_function(matrix)

        s_min = self._score_min if self._score_min is not None else -0.5
        s_max = self._score_max if self._score_max is not None else 0.5
        span = (s_max - s_min) if (s_max - s_min) > 1e-9 else 1.0

        results: List[IsolationForestDetectionResult] = []
        for idx, vec in enumerate(vectors):
            is_anom = bool(int(preds[idx]) == -1)
            raw_s = float(raw_scores[idx])
            # Lower decision_function => more anomalous => higher severity index in [0, 1]
            norm_sev = max(0.0, min(1.0, (s_max - raw_s) / span))

            # Deterministic standardized magnitude attribution
            contribs: List[Tuple[float, str]] = []
            for col in self.numeric_features:
                val = vec.numeric_features[col]
                med = self._train_medians[col]
                scale = self._train_scales[col]
                eff_val = float(val) if val is not None else med
                z_dev = (eff_val - med) / scale
                contribs.append((abs(z_dev), f"{col} (z={z_dev:+.2f})"))
            contribs.sort(key=lambda item: (-item[0], item[1]))
            top_feats = [label for _, label in contribs[:3]]

            imputed_cols = missing_per_row[idx]
            if is_anom:
                reason = (
                    f"Isolation Forest classified transaction as anomalous "
                    f"(decision_score={raw_s:.4f}, severity_index={norm_sev:.3f}, "
                    f"top_drivers={', '.join(top_feats)})."
                )
            else:
                reason = (
                    f"Isolation Forest classified transaction as in-distribution "
                    f"(decision_score={raw_s:.4f}, severity_index={norm_sev:.3f})."
                )

            results.append(
                IsolationForestDetectionResult(
                    transaction_id=vec.transaction_id,
                    is_anomaly=is_anom,
                    raw_decision_score=raw_s,
                    anomaly_severity_index=round(norm_sev, 6),
                    model_version=self.model_version,
                    feature_schema_hash=self.feature_schema_hash,
                    imputed_features=imputed_cols,
                    top_contributing_features=top_feats,
                    reason=reason,
                )
            )
        return results

    def save(self, artifact_path: Path) -> Path:
        """Saves fitted pipeline and version/schema metadata to disk."""
        if self._pipeline is None:
            raise ModelArtifactError("Cannot save an unfitted IsolationForestDetector.")
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        bundle = {
            "pipeline": self._pipeline,
            "model_version": self.model_version,
            "feature_schema_hash": self.feature_schema_hash,
            "numeric_features": self.numeric_features,
            "categorical_features": self.categorical_features,
            "n_estimators": self.n_estimators,
            "contamination": self.contamination,
            "random_state": self.random_state,
            "score_min": self._score_min,
            "score_max": self._score_max,
            "train_medians": self._train_medians,
            "train_scales": self._train_scales,
            "train_sample_count": self._train_sample_count,
        }
        joblib.dump(bundle, artifact_path)

        meta_path = artifact_path.with_suffix(".metadata.json")
        meta = {
            "model_version": self.model_version,
            "feature_schema_hash": self.feature_schema_hash,
            "numeric_features": list(self.numeric_features),
            "categorical_features": list(self.categorical_features),
            "n_estimators": self.n_estimators,
            "contamination": self.contamination,
            "random_state": self.random_state,
            "train_sample_count": self._train_sample_count,
        }
        meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return artifact_path

    @classmethod
    def load(cls, artifact_path: Path) -> "IsolationForestDetector":
        """Loads persisted IsolationForestDetector and verifies schema hash compatibility."""
        if not artifact_path.exists():
            raise ModelArtifactError(f"Model artifact not found: '{artifact_path}'.")
        bundle = joblib.load(artifact_path)
        if not isinstance(bundle, dict) or "pipeline" not in bundle:
            raise ModelArtifactError(f"Malformed model artifact at '{artifact_path}'.")

        num_feats = tuple(bundle["numeric_features"])
        cat_feats = tuple(bundle["categorical_features"])
        expected_hash = compute_feature_schema_hash(num_feats, cat_feats)
        if bundle.get("feature_schema_hash") != expected_hash:
            raise ModelArtifactError(
                f"Corrupt or incompatible feature schema hash in '{artifact_path}'."
            )

        det = cls(
            n_estimators=int(bundle["n_estimators"]),
            contamination=bundle["contamination"],
            random_state=int(bundle["random_state"]),
            model_version=str(bundle["model_version"]),
            numeric_features=num_feats,
            categorical_features=cat_feats,
        )
        det._pipeline = bundle["pipeline"]
        det._score_min = bundle.get("score_min")
        det._score_max = bundle.get("score_max")
        det._train_medians = dict(bundle.get("train_medians", {}))
        det._train_scales = dict(bundle.get("train_scales", {}))
        det._train_sample_count = int(bundle.get("train_sample_count", 0))
        return det
