"""What the product writes into its data folder. A backup is built from this list and from nothing else.

A name that is not here is skipped, counted and named in the result of the backup: it may be a note, a key or a settings
file that somebody put beside the data. When the product starts to write a new file or folder at one of these levels,
its name belongs here, or no backup will hold it. ``backend/tests/test_team_contents_names_2026_12_23.py`` fails for a name
in the code that is not here; ``backend/tests/data_names_plugin.py`` lists, for any test run, the names in the data folders
of the tests that are missing here.

The lists end at the folders whose content the product names after photos, models, jobs and versions. All of it is kept.
"""

from fnmatch import fnmatchcase
import os
from pathlib import PurePosixPath

SIDECARS = ("-wal", "-shm", "-journal")

ROOT = {
    "projects", "state", "flows", "splits", "thumbs", "cache", "weights", "accounts", "assistant", "tls",
    "inspection-folders.sqlite", "inspection-copies.sqlite", "line-decisions.sqlite", "line-keys.sqlite", "server-settings",
    ".team-data-root.json", "line-timing.sqlite",
    "upgrade-comparison.json",
}
# Beside the projects themselves.
PROJECTS = {"deleted-projects.jsonl", ".context.sqlite3", "dataset_index.sqlite3", "inspection_run_index.sqlite3", "flowcharts",
            ".active_project.json", ".recent_projects.json", ".v2-training-times.sqlite"}
PROJECT = {
    "project.json", "v2", "annotations", "calibrations", "comparisons", "comparison_jobs.sqlite3",
    "configuration_changes.sqlite3", "dataset", "dataset_imports", "delivery", "drafts", "draft.json",
    "evaluations", "exports", "feature_label_models", "fixture_references", "fleet", "flow_compare_inputs",
    "flow_evaluations", "flowcharts", "inspection_history.sqlite3", "label_suggestions", "labeling_jobs",
    "labelsets", "labelsets.json", "model_comparisons", "model_deployments.sqlite3", "models", "preferences.json",
    "reports", "runtime_service", "semantic_labeling.json", "splits", "upload-receipts.sqlite", "versions",
    "migration_admission.lock", "runtime_lifecycle.lock", ".local-host-imports", ".metadata_locks", ".migrations",
    ".preferences.lock", ".retention", ".v2-training-times.sqlite",
}
V2 = {
    # Keep the index in line-originals and both groups. team_restore omits only the photo bytes
    # identified by line_originals.left_out (unreviewed automatic passes).
    "line-originals", "line-passes", "drift-watch.sqlite", "anomaly-score-maps.sqlite", "shown.sqlite",
    "acceleration.sqlite", "alert-delivery.lock", "alert-mail.lock", "catalog.sqlite", "defect-book",
    "evaluation-jobs.sqlite", "unseen-comparisons.sqlite", "evaluation-sheets", "photo-pixels.sqlite", "excluded", "family-inputs", "field-holdout", "inspections", "label-drafts.sqlite",
    "label-staging", "line-decisions.sqlite", "line-ledger.json", "manifests", "originals", "originals-ready", "pending-move.json",
    "photos", "upright", "reading-drafts.sqlite", "reports", "smallest-defect.sqlite", "state.json", "synthetic-previews",
    "training", "training-curves", "training-requests", "unlabeled", "upload-receipts.sqlite", "runtime_lifecycle.lock", ".line",
    ".retired-originals", ".uploads", "model-input-segmentation-*",
}
ACCOUNTS = {"accounts.sqlite"}
ASSISTANT = {"assistant.sqlite"}
STATE = {
    "auth", "compute_profiles.json", "getitune-weights", "jobs", "local_jobs", "remote_jobs", "onboarding.json",
    "examples", "proxy-client-address-missing.json", "resource_leases.sqlite3", "runtime-install.json",
    "inspection-device.json", "worker_preflight.json", "worker_preflight_runs", "global-active.json",
    "migration_admission.lock",
    "application-active.json", "application-update-pending.json", ".global-*", ".application-*",
}
# Only the names deploy/self-signed-cert and the guide use. A certificate under any other name is recognised by content.
TLS = {"server.crt", "server.key"}

# upgrade_return.py keeps the data of the previous release beside the live data, for a return. A data folder that is a mount
# point holds the data of the newer release as well, once a return has set it aside. Neither belongs to the data: no backup
# takes them and no restore touches them.
KEPT, SET_ASIDE = ".before-upgrade", ".after-upgrade-"

# Written by the product and left out on purpose. test_team_contents_names_2026_12_23.py asks for one or the other.
LEFT_OUT = {
    ".team-restore-awaiting.json": "administrator acknowledgement belongs to an unfinished restore",
    "photo-orientation.jsonl": "partial orientation check, repeated on the restored originals",
    "backups": "the backups themselves and their records", "tmp": "temporary files",
    "admin-password": "the first password, until it is read once", "secrets": "secret files stay with the installation",
    "assistant-subscriptions": "personal sign-ins (assistant/); each member signs in again",
    ".server.lock": "the lock of a running server (server_lock.py, Windows only)",
    ".team-backup.json": "the list inside an archive", ".team-restore-incomplete": "the mark of an unfinished restore",
    KEPT: "the data of the previous release, kept for a return", SET_ASIDE + "*": "data that a return set aside",
}

LEVELS = {("accounts",): ACCOUNTS, ("assistant",): ASSISTANT, ("state",): STATE, ("tls",): TLS}


def beside_the_data(name):
    """An entry at the top of the data folder that is not part of the data."""
    return name in (KEPT, "lost+found") or name.startswith(SET_ASIDE)


def _names(parent):
    """The names the product uses in a folder, or None where everything is the product's."""
    parts = parent.parts
    if not parts:
        return ROOT
    if parts == ("projects",):
        return PROJECTS
    if parts[0] == "projects" and parts[1] not in PROJECTS:  # a project; the shared folders beside them are kept whole
        return PROJECT if len(parts) == 2 else V2 if len(parts) == 3 and parts[2] == "v2" else None
    return LEVELS.get(parts)


def _listed(name, names):
    for suffix in SIDECARS:
        if name.endswith(suffix) and PurePosixPath(name.removesuffix(suffix)).suffix in (".sqlite", ".sqlite3", ".db"):
            name = name.removesuffix(suffix)
    return name in names or any(fnmatchcase(name, pattern) for pattern in names if "*" in pattern)


def is_project(folder):
    """A project folder holds project.json, or at least the v2 folder of a project that lost it."""
    return os.path.lexists(folder / "project.json") or os.path.lexists(folder / "v2")


def written_by_product(root, relative):
    """``relative``: PurePosixPath of an entry below the data folder whose parent folder is already part of the backup."""
    parent = relative.parent
    names = _names(parent)
    if names is None or _listed(relative.name, names):
        return True
    if parent.parts == ("projects",) and (root / relative).is_dir():
        return is_project(root / relative)
    if parent.parts == ("tls",):
        from backend.key_material import certificate

        path = root / relative
        return not path.is_symlink() and path.is_file() and certificate(path)
    return False
