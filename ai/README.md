# Smart Classroom AI

T05 collects labeled sensor sessions and trains and exports the UNO #1 occupancy model. T09 scores gateway telemetry windows with Isolation Forest. The committed dataset, model, and evaluation results are **SYNTHETIC**: they are demonstrations, not evidence of real classroom performance. Replace them with independently collected and labeled sessions before drawing conclusions.

Run from the repository root with Python 3.12 and the shared virtualenv. If dependencies need installation, use `python -m pip install -r ai/requirements.txt` in that environment. No secrets are needed by these scripts.

## Collect, train, export, flash

1. Flash UNO #1's `collect` environment when that firmware is available; connect the serial port. Capture separate recording sessions with unique IDs and known labels:

   ```powershell
   python ai/tinyml/collection/collect_serial.py --port COM3 --label ACTIVE --session class_01
   python ai/tinyml/collection/collect_serial.py --port COM3 --label IDLE --session empty_01
   ```

   Stop each capture with Ctrl+C. Records append to ignored `ai/tinyml/dataset/raw/<session>.csv`; do not reuse a session ID for a different recording. Empty sensor fields remain empty and non-CSV log lines are ignored. Record multiple independent sessions for both classes, including difficult conditions.

2. For the synthetic demonstration, regenerate the 24 clearly named files and train/export:

   ```powershell
   python -m ai.tinyml.collection.synth_dataset
   python -m ai.tinyml.training.pipeline --dataset synthetic
   ```

   For real captures use `python -m ai.tinyml.training.pipeline --dataset raw`. The pipeline requires at least six distinct session files and both training classes. It splits files by session, fits scaling on training windows only, trains the Keras network, evaluates held-out windows, converts to full integer int8 and evaluates the interpreter. It writes `ai/tinyml/model/metrics.json`, `model_int8.tflite`, and the generated `firmware/uno-sensor/include/tinyml_model.h`. The console lists float/int8 accuracy, macro F1, confusion matrices and actual operations. Labels are `[IDLE, ACTIVE]`. Avoid reporting synthetic scores as measured real-world accuracy.

3. Build and flash when the sensor firmware is integrated: `pio run -d firmware/uno-sensor -e dev -t upload`. The firmware must standardize with the exported arrays and quantize/dequantize using the model tensor parameters. The 16 KiB arena is a starting allocation and needs verification on the board.

Each sliding window contains exactly ten consecutive samples from one session. A sample with any invalid sensor field is discarded entirely; fewer than five valid samples skips the window. Light is normalized by 4095, its standard deviation is population std, and temperature slope uses the first and last valid samples divided by valid count minus one. Mixed-label windows are excluded from training and evaluation.

## Anomaly worker

Set `SQLITE_PATH` in the environment or root `.env`; relative paths resolve from the repository root, default `data/classroom.db`. Start the gateway first so the database directory and telemetry table exist. Run:

```powershell
python ai/anomaly-detection/train.py
python ai/anomaly-detection/worker.py --once
python ai/anomaly-detection/worker.py
python ai/anomaly-detection/evaluate.py
```

The worker runs every 60 seconds and scores completed UTC minute windows per node. It fits an ignored local joblib model automatically if absent and at least 30 usable historical windows exist; otherwise it logs and skips. Windows lacking an entire temperature, humidity, light or PIR series are skipped. Scores are Isolation Forest decision values (negative means anomaly), with one row per node and window; existing scores are not overwritten on retraining. Retrain explicitly after collecting representative normal history. Training on historical data may include faults, and initial scores include the training windows. The synthetic injection evaluation writes `ai/anomaly-detection/metrics.json`; it is not a real incident benchmark.

## Verification and status

```powershell
python -m pytest tests/ai -q
pio run -d firmware/uno-sensor -e dev
```

Synthetic training, int8 interpreter inference, feature calculations, session separation and SQLite worker behavior are covered locally. No physical serial capture, flash, on-board inference, sensor accuracy, arena sizing, or real-world anomaly performance has been verified. At this worktree's current baseline UNO #1 `src/main.cpp` is a stub, so its successful build does not exercise the generated model header or collect mode; integration belongs to the sensor firmware engineer.
