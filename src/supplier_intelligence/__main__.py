"""
ProcuraX | ST2-SUP-001 Offline CLI
Subcommands:
    generate-dataset   Generate and validate seeded synthetic procurement dataset
    validate-dataset   Validate an existing synthetic dataset JSON bundle
    train              Train Isolation Forest model unsupervised on TRAIN split only
    detect             Run Ensemble (IQR + Isolation Forest) anomaly detection on split
    evaluate           Run held-out benchmark comparing IQR, Isolation Forest, Ensemble
    supplier-score     Compute causal explainable Supplier Performance Index (SPI) scores
"""
import argparse
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
from typing import Dict, List, Optional, Sequence

from src.supplier_intelligence.anomaly.ensemble import EnsembleAnomalyDetector
from src.supplier_intelligence.anomaly.iqr_detector import IQRPriceAnomalyDetector
from src.supplier_intelligence.anomaly.isolation_forest import IsolationForestDetector
from src.supplier_intelligence.dataset.generator import (
    DEFAULT_DATASET_DIR,
    generate_synthetic_dataset,
    load_dataset,
    save_dataset,
)
from src.supplier_intelligence.dataset.schemas import DatasetGenerationConfig
from src.supplier_intelligence.dataset.validation import validate_dataset
from src.supplier_intelligence.enums import AnomalyDecision, DatasetSplit
from src.supplier_intelligence.evaluation.benchmark import evaluate_on_dataset
from src.supplier_intelligence.features.engineering import FeatureEngineer
from src.supplier_intelligence.reporting.serialization import (
    model_to_canonical_json,
    write_json_report,
)
from src.supplier_intelligence.scoring.supplier_performance import SupplierPerformanceScorer

DEFAULT_MODEL_PATH = Path("data/synthetic/procurement/models/iforest_v1.joblib")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.supplier_intelligence",
        description="ProcuraX Offline Procurement Anomaly Detection & Supplier Intelligence CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    gen_p = sub.add_parser("generate-dataset", help="Generate deterministic synthetic procurement dataset.")
    gen_p.add_argument("--seed", type=int, default=42)
    gen_p.add_argument("--n-transactions", type=int, default=600)
    gen_p.add_argument("--anomaly-rate", type=Decimal, default=Decimal("0.12"))
    gen_p.add_argument("--missingness-rate", type=Decimal, default=Decimal("0.04"))
    gen_p.add_argument("--output-dir", type=Path, default=DEFAULT_DATASET_DIR)

    val_p = sub.add_parser("validate-dataset", help="Validate synthetic dataset integrity & split separation.")
    val_p.add_argument("--input", type=Path, required=True)

    tr_p = sub.add_parser("train", help="Fit Isolation Forest unsupervised on TRAIN split.")
    tr_p.add_argument("--dataset", type=Path, required=True)
    tr_p.add_argument("--model-output", type=Path, default=DEFAULT_MODEL_PATH)
    tr_p.add_argument("--contamination", type=float, default=0.12)
    tr_p.add_argument("--n-estimators", type=int, default=150)
    tr_p.add_argument("--random-state", type=int, default=42)
    tr_p.add_argument("--model-version", type=str, default="iforest-v1.0.0")

    det_p = sub.add_parser("detect", help="Run causal Ensemble anomaly detection on VALIDATION or TEST split.")
    det_p.add_argument("--dataset", type=Path, required=True)
    det_p.add_argument("--model", type=Path, default=None)
    det_p.add_argument("--split", choices=["VALIDATION", "TEST"], default="TEST")
    det_p.add_argument("--output", type=Path, default=None)

    eval_p = sub.add_parser("evaluate", help="Benchmark IQR, Isolation Forest, and Ensemble on held-out split.")
    eval_p.add_argument("--dataset", type=Path, required=True)
    eval_p.add_argument("--model", type=Path, default=None)
    eval_p.add_argument("--split", choices=["VALIDATION", "TEST"], default="TEST")
    eval_p.add_argument("--output", type=Path, default=None)

    spi_p = sub.add_parser("supplier-score", help="Compute causal Supplier Performance Index (SPI) scores.")
    spi_p.add_argument("--dataset", type=Path, required=True)
    spi_p.add_argument("--supplier-id", type=str, default=None)
    spi_p.add_argument("--cutoff-date", type=str, default=None)
    spi_p.add_argument("--model", type=Path, default=None)
    spi_p.add_argument("--output", type=Path, default=None)

    return parser


def _resolve_split_vectors(dataset, split: DatasetSplit):
    eng = FeatureEngineer()
    train_txns = [t for t in dataset.transactions if t.split == DatasetSplit.TRAIN]
    val_txns = [t for t in dataset.transactions if t.split == DatasetSplit.VALIDATION]
    test_txns = [t for t in dataset.transactions if t.split == DatasetSplit.TEST]
    if split == DatasetSplit.VALIDATION:
        return eng.extract_batch_sequential(val_txns, prior_context=train_txns)
    return eng.extract_batch_sequential(test_txns, prior_context=train_txns + val_txns)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "generate-dataset":
            cfg = DatasetGenerationConfig(
                seed=args.seed,
                n_transactions=args.n_transactions,
                price_anomaly_rate=args.anomaly_rate,
                missingness_rate=args.missingness_rate,
            )
            dataset = generate_synthetic_dataset(cfg)
            saved_path = save_dataset(dataset, output_dir=args.output_dir)
            payload = {
                "saved_path": str(saved_path),
                "metadata": dataset.metadata.model_dump(mode="json"),
            }
            print(model_to_canonical_json(payload))
            return 0

        if args.command == "validate-dataset":
            dataset = load_dataset(args.input)
            validate_dataset(dataset)
            payload = {
                "valid": True,
                "dataset_id": dataset.metadata.dataset_id,
                "total_transactions": dataset.metadata.total_transactions,
                "split_counts": dataset.metadata.split_counts,
            }
            print(model_to_canonical_json(payload))
            return 0

        if args.command == "train":
            dataset = load_dataset(args.dataset)
            train_txns = [t for t in dataset.transactions if t.split == DatasetSplit.TRAIN]
            train_vecs = FeatureEngineer().extract_batch_sequential(train_txns)
            det = IsolationForestDetector(
                n_estimators=args.n_estimators,
                contamination=args.contamination,
                random_state=args.random_state,
                model_version=args.model_version,
            ).fit(train_vecs)
            out_path = det.save(args.model_output)
            payload = {
                "model_path": str(out_path),
                "model_version": det.model_version,
                "feature_schema_hash": det.feature_schema_hash,
                "train_samples": len(train_vecs),
            }
            print(model_to_canonical_json(payload))
            return 0

        if args.command == "detect":
            dataset = load_dataset(args.dataset)
            split_enum = DatasetSplit(args.split)
            target_vecs = _resolve_split_vectors(dataset, split_enum)
            if_det = IsolationForestDetector.load(args.model) if args.model else None
            ensemble = EnsembleAnomalyDetector(
                iqr_detector=IQRPriceAnomalyDetector(),
                isolation_forest_detector=if_det,
            )
            results = ensemble.detect_batch(target_vecs)
            if args.output:
                write_json_report(results, args.output)
            print(model_to_canonical_json(results))
            return 0

        if args.command == "evaluate":
            dataset = load_dataset(args.dataset)
            split_enum = DatasetSplit(args.split)
            if_det = IsolationForestDetector.load(args.model) if args.model else None
            report = evaluate_on_dataset(
                dataset,
                fitted_detector=if_det,
                evaluation_split=split_enum,
            )
            if args.output:
                write_json_report(report, args.output)
            print(model_to_canonical_json(report))
            return 0

        if args.command == "supplier-score":
            dataset = load_dataset(args.dataset)
            cutoff = (
                date.fromisoformat(args.cutoff_date)
                if args.cutoff_date
                else max(t.order_date for t in dataset.transactions)
            )
            causal_txns = [t for t in dataset.transactions if t.order_date <= cutoff]
            eng = FeatureEngineer()
            vecs = eng.extract_batch_sequential(causal_txns)
            if_det = IsolationForestDetector.load(args.model) if args.model else None
            ens = EnsembleAnomalyDetector(
                iqr_detector=IQRPriceAnomalyDetector(),
                isolation_forest_detector=if_det,
            )
            det_results = ens.detect_batch(vecs)
            anom_counts: Dict[str, int] = {}
            for r in det_results:
                if r.decision in (AnomalyDecision.ANOMALOUS, AnomalyDecision.SUSPICIOUS):
                    anom_counts[r.supplier_id] = anom_counts.get(r.supplier_id, 0) + 1

            scorer = SupplierPerformanceScorer()
            if args.supplier_id:
                out_scores: List = [
                    scorer.score_supplier(
                        args.supplier_id,
                        dataset.transactions,
                        cutoff_date=cutoff,
                        anomaly_counts_by_supplier=anom_counts,
                    )
                ]
            else:
                out_scores = scorer.score_all_suppliers(
                    dataset.transactions,
                    cutoff_date=cutoff,
                    anomaly_counts_by_supplier=anom_counts,
                )
            if args.output:
                write_json_report(out_scores, args.output)
            print(model_to_canonical_json(out_scores))
            return 0

        return 1
    except Exception as exc:
        print(f"Error in supplier_intelligence CLI: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
