"""Durable status and telemetry for the owned local training worker."""
import errno
import json
import os
import re
import tempfile
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from backend.engine.file_replace import replace_file

PROTOCOL_VERSION = 1

def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    """Publish a full JSON document with one same-directory rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}-", suffix=".tmp", delete=False) as writer:
            temporary = Path(writer.name)
            json.dump(payload, writer, ensure_ascii=False, sort_keys=True)
            writer.write("\n")
            writer.flush()
            os.fsync(writer.fileno())
        # the app reads this status many times a second; on Windows a file it holds open cannot be replaced at once
        replace_file(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def epoch_row(epoch: int, train_loss: Any, val_loss: Any, lr: Any, metrics: dict | None) -> dict[str, Any]:
    """One epoch of the training curve as the status and the job receipt keep it.

    Validation scores are kept per epoch (not only the latest), limited to finite numbers under short names, so a
    finished training keeps the whole curve. Absent values stay None; nothing is filled in."""
    kept = {}
    for key, value in (metrics or {}).items():
        number = _number(value)
        if number is not None and isinstance(key, str) and len(key) <= 48 and len(kept) < 16:
            kept[key] = number
    return {"epoch": int(epoch), "train_loss": _number(train_loss), "val_loss": _number(val_loss),
            "lr": _number(lr), **({"metrics": kept} if kept else {})}


class _StatusWriter:
    def __init__(self, run_dir: Path, job_id: str, operation: str = "train",
                 spec_sha256: str | None = None):
        self.path = run_dir / "status.json"
        self._lock = threading.Lock()
        self._payload: dict[str, Any] = {
            "protocol_version": PROTOCOL_VERSION,
            "job_id": job_id,
            "operation": operation,
            "spec_sha256": spec_sha256,
            "status": "preparing",
            "current_epoch": 0,
            "total_epochs": 0,
            "current_step": 0,
            "total_steps": 0,
            "train_loss": None,
            "val_loss": None,
            "loss_history": [],
            "best_metric": None,
            "device": None,
            "error": None,
            "updated_at": _timestamp(),
        }
        _atomic_json(self.path, self._payload)
        # Allocate data blocks while space is available. Terminal failure can
        # overwrite these blocks even when an atomic replacement needs space.
        self.terminal_path = run_dir / "terminal_status.json"
        with self.terminal_path.open("w", encoding="utf-8") as reserve:
            os.chmod(self.terminal_path, 0o600)
            reserve.write(json.dumps({"protocol_version": PROTOCOL_VERSION, "job_id": job_id,
                                      "operation": operation, "status": "preparing"}).ljust(4096))
            reserve.flush()
            os.fsync(reserve.fileno())

    def update(self, **changes: Any) -> dict[str, Any]:
        with self._lock:
            return self._apply(changes)

    def acknowledge_cancel(self, at: float | None = None) -> dict[str, Any]:
        """Record the worker's cancel acknowledgement (S1-04). The status becomes 'stopping' unless it is already
        terminal; the check and the write happen under the same lock, so a finishing run is never reopened."""
        with self._lock:
            changes: dict[str, Any] = {"cancel_acknowledged_at": time.time() if at is None else at}
            if self._payload.get("status") not in ("completed", "failed", "aborted"):
                changes["status"] = "stopping"
            return self._apply(changes)

    def _apply(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Write the payload with these changes; the caller holds self._lock."""
        self._payload.update(changes)
        self._payload["updated_at"] = _timestamp()
        try:
            _atomic_json(self.path, self._payload)
        except OSError as exc:
            if exc.errno not in (errno.ENOSPC, errno.EDQUOT) or self._payload["status"] not in {"failed", "aborted"}:
                raise
            terminal = {key: self._payload[key] for key in
                        ("protocol_version", "job_id", "operation", "spec_sha256", "status", "error", "updated_at")}
            terminal["status_storage"] = "reserved_blocks"
            encoded = json.dumps(terminal, ensure_ascii=True).encode("utf-8")
            if len(encoded) > 4096:
                terminal["error"] = str(terminal.get("error") or "")[:500]
                encoded = json.dumps(terminal, ensure_ascii=True).encode("utf-8")
            with self.terminal_path.open("r+b", buffering=0) as reserve:
                reserve.write(encoded.ljust(4096, b" "))
                os.fsync(reserve.fileno())
        return self._payload.copy()


class _TrainingStatusCallback:
    """Match UnifiedAutoMLTrainer's callback methods without loading torch."""

    def __init__(self, writer: _StatusWriter):
        self.writer = writer
        self.start_metrics = {}

    def on_training_start(self, config: dict[str, Any]) -> None:
        # These counters travel with metrics through live status, restart and the terminal receipt.
        # The curve and the saved checkpoint always use round numbers within one start.
        changes = {}
        if config.get("scratchStart") == 1:
            self.start_metrics = {"scratchPending": 1}
            changes.update(metrics=self.start_metrics)
        elif config.get("scratchStart") == 2:
            self.start_metrics = {"firstRounds": self.writer._payload["current_epoch"]}
            changes.update(current_epoch=0, current_step=0, total_steps=0, train_loss=None, val_loss=None,
                           loss_history=[], metrics=self.start_metrics)
        self.writer.update(total_epochs=int(config.get("epochs") or 0), device=config.get("device"), **changes)

    def on_step_end(self, step: int, total_steps: int, current_loss: float, epoch: int) -> None:
        self.writer.update(current_epoch=epoch + 1, current_step=step + 1, total_steps=total_steps,
                           train_loss=current_loss)

    def on_epoch_end(self, epoch: int, total_epochs: int, train_loss: float, val_loss: float,
                     lr: float, metrics: dict[str, float]) -> None:
        history = [row for row in self.writer._payload["loss_history"] if row["epoch"] != epoch + 1]
        history.append(epoch_row(epoch + 1, train_loss, val_loss, lr, metrics))
        if self.start_metrics.get("scratchPending") and metrics.get("defects"):
            from backend.engine.training_rounds import tells_nothing
            if not tells_nothing(metrics):
                self.start_metrics = {}  # a round can be kept, so no second start is possible
        self.writer.update(current_epoch=epoch + 1, total_epochs=total_epochs,
                           train_loss=train_loss, val_loss=val_loss,
                           metrics={**metrics, **self.start_metrics} if self.start_metrics else metrics, loss_history=history[-500:])

    def on_hardware_stats(self, stats: dict[str, Any]) -> None:
        self.writer.update(device_type=stats.get("device_type"), gpu_name=stats.get("gpu_name"))

    def on_training_completed(self, job_id: str, duration_seconds: float, best_metric: float,
                              model_path: str) -> None:
        # Completion is published only after artifact hashes are recorded.
        self.writer.update(best_metric=best_metric, duration_seconds=duration_seconds)

    def on_training_aborted(self, epoch: int, reason: str) -> None:
        # Keep the last displayed progress: the trainer's abort epoch is zero
        # based and can also be zero when cancelled during preparation.
        self.writer.update(status="stopping")

    def on_error(self, error: Exception, stage: str) -> None:
        self.writer.update(error=f"{stage}: {error}")


def _public_error(exc: Exception, run_dir: Path) -> str:
    """Keep worker filesystem locations out of status returned to the app."""
    if isinstance(exc, OSError):
        message = exc.strerror or type(exc).__name__
    else:
        message = str(exc)
    message = message.replace(str(run_dir.parent.resolve()), "<remote-runs>")
    message = re.sub(r"(?<![A-Za-z0-9])/(?:[^\s'\"<>:])+", "<remote-path>", message)
    return f"{type(exc).__name__}: {message}"[:500]


def _failed_status(status: "_StatusWriter", exc: Exception, run_dir: Path) -> dict[str, Any]:
    """Keep a private traceback for diagnosis while the API gets a redacted error."""
    try:
        log_path = run_dir / "worker_error.log"
        descriptor = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as log:
            log.write(traceback.format_exc())
        os.chmod(log_path, 0o600)
    except OSError:
        pass
    return status.update(status="failed", error=_public_error(exc, run_dir))
