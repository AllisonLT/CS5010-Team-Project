"""Score the frozen damped-trend artifacts once on the held-out test partition (FR-9, NFR-3).

Nothing is selected or fitted here: lag and weight are read from the saved
artifacts that evaluate_trend.py chose on validation data. Run this only after
the models are frozen; re-tuning after looking at these numbers would leak the
test set into model selection.
"""
import argparse
import json
from pathlib import Path

from cold_storage_ml.baseline import load_partition
from cold_storage_ml.forecast_models import SUPPORTED_HORIZONS_MINUTES
from cold_storage_ml.residual_forecasting import residual_examples
from cold_storage_ml.trend_forecasting import evaluate_trend

TARGET_IMPROVEMENT = 0.10


def improvement(model_mae: float, persistence_mae: float) -> float:
    return (persistence_mae - model_mae) / persistence_mae


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--test', type=Path, default=Path('data/processed/forecasting/test.csv'))
    parser.add_argument('--artifact-dir', type=Path, default=Path('models/artifacts/forecasting/trend'))
    parser.add_argument('--results-dir', type=Path, default=Path('data/processed/forecasting/trend'))
    args = parser.parse_args()
    if args.test.name.lower() != 'test.csv':
        parser.error('Requires the held-out test.csv partition')
    test = load_partition(str(args.test))
    report = {'evaluation_partition': 'test',
              'note': 'Frozen validation-selected parameters; no selection on test.',
              'target_improvement_over_persistence': TARGET_IMPROVEMENT,
              'horizons': {}}
    for horizon in SUPPORTED_HORIZONS_MINUTES:
        artifact = args.artifact_dir / f'damped_trend_{horizon}min.json'
        config = json.loads(artifact.read_text(encoding='utf-8'))
        _, scores = evaluate_trend(residual_examples(test, horizon),
                                   {'lag_minutes': config['lag_minutes'], 'weight': config['weight']})
        model_mae = scores['model']['mae']
        persistence_mae = scores['matched_persistence']['mae']
        gain = improvement(model_mae, persistence_mae)
        report['horizons'][str(horizon)] = {
            'lag_minutes': config['lag_minutes'], 'weight': config['weight'],
            'examples': scores['model']['count'],
            'scores': scores, 'improvement': gain, 'meets_target': gain >= TARGET_IMPROVEMENT,
            'improvement_by_sensor': {
                sensor: improvement(values['model']['mae'], values['matched_persistence']['mae'])
                for sensor, values in scores['by_sensor'].items()},
        }
        print(f'{horizon} min: MAE={model_mae:.5f}, persistence={persistence_mae:.5f}, '
              f'improvement={gain:.1%} ({"meets" if gain >= TARGET_IMPROVEMENT else "misses"} the 10% target)',
              flush=True)
    args.results_dir.mkdir(parents=True, exist_ok=True)
    (args.results_dir / 'test_trend_metrics.json').write_text(json.dumps(report, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
