"""
backend/main.py

FastAPI Entry Point & Desktop Daemon Server for Vision AI Studio.
Handles:
  - Ephemeral port socket allocation with machine-parseable stdout logging (VISION_AI_STUDIO_PORT=<port>)
  - Health check endpoint (GET /health) strictly conforming to PROJECT.md line 144
  - WebSocket telemetry route registration (/ws/telemetry, /ws/training)
  - All REST API routes (/api/project, /api/dataset, /api/annotations, /api/training, /api/evaluation, /api/report, /api/errors)
  - CORS configuration for Electron renderer origins
  - Graceful shutdown signal interceptors (SIGTERM, SIGINT) and lifespan resource cleanup
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import secrets
import socket
import sqlite3
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

# Ensure project root is on sys.path for unified backend imports
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Query, Path as ApiPath
from fastapi.middleware.cors import CORSMiddleware
import httpx
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

# Compatibility patch for Starlette TestClient with httpx >= 0.28.0
_orig_httpx_init = httpx.Client.__init__
def _compat_httpx_init(self, *args, app=None, **kwargs):
    return _orig_httpx_init(self, *args, **kwargs)
httpx.Client.__init__ = _compat_httpx_init

from backend import line_records, release_gate
from backend.api.routes_automation import router as automation_router
from backend.automation.catalog import is_catalog_metadata
from backend.product_version import VERSION
from backend.api.routes_annotation import router as annotation_router
from backend.api.routes_compute import router as compute_router
from backend.api.routes_dataset import router as dataset_router
from backend.api.routes_dataset_imports import router as dataset_imports_router
from backend.api.routes_image_library import router as image_library_router
from backend.api.routes_job_events import router as job_events_router
from backend.api.routes_dataset_versions import router as dataset_versions_router
from backend.api.routes_dataset_metadata import router as dataset_metadata_router, format_router as dataset_format_router
from backend.api.routes_evaluation import router as evaluation_router
from backend.api.routes_evaluation_history import router as evaluation_history_router
from backend.api.routes_export import router as export_router
from backend.api.routes_data_workbench import router as data_workbench_router
from backend.api.routes_team_data import router as team_data_router
from backend.api.routes_flow_workspace import router as flow_workspace_router
from backend.api.routes_flow_evaluation import router as flow_evaluation_router
from backend.api.routes_image_truth import router as image_truth_router
from backend.api.routes_training_workspace import router as training_workspace_router
from backend.api.routes_product_delivery import router as product_delivery_router
from backend.api.routes_flowchart import router as flowchart_router
from backend.api.routes_inspections import router as inspections_router
from backend.api.routes_label_suggestions import router as label_suggestions_router
from backend.api.routes_label_candidates import router as label_candidates_router
from backend.api.routes_training_engine import router as training_engine_router
from backend.api.routes_model_deployments import router as model_deployments_router
from backend.api.routes_model_catalog import router as model_catalog_router
from backend.api.routes_model_execution import router as model_execution_router
from backend.api.routes_workers import router as workers_router
from backend.api.routes_onboarding import router as onboarding_router
from backend.api.routes_provenance import router as provenance_router
from backend.api.routes_project import get_current_project, router as project_router
from backend.api.routes_project_preferences import router as project_preferences_router
from backend.api.routes_automated_training import router as automated_training_router
from backend.api.routes_geometry import router as geometry_router
from backend.api.routes_accounts import router as accounts_router
from backend.api.routes_mask_exchange import router as mask_exchange_router
from backend.api.routes_class_rename import router as class_rename_router
from backend.api.routes_artifacts import router as artifacts_router
from backend.api.routes_local_trace import router as local_trace_router
from backend.api.routes_report import router as report_router
from backend.api.v2 import install_error_handlers as install_v2_error_handlers, is_collection_path as is_v2_collection_path, path_project_id as v2_path_project_id, router as v2_router
from backend.api.routes_training import router as training_router, training_job_manager
from backend.api.websocket_telemetry import broadcaster, router as telemetry_router
from backend.engine.device import clear_device_cache, get_device, get_device_info
from backend.engine.annotation_storage import (
    reset_request_annotation_root, reset_request_project_root,
    set_request_annotation_root, set_request_project_root,
)
from backend.engine.dataset_loaders import reset_request_split_root, set_request_split_root
from backend.utils.error_catalog import (
    CATALOG,
    ErrorCatalogItem,
    format_error_response,
    get_all_errors,
    get_error,
)

logger = logging.getLogger("vision_ai_studio.daemon")


from backend.contracts.context import (
    ArtifactRef, ArtifactRegistration, ContextRegistry, current_project_context,
    declared_context, get_project_context,
)


# The older editor's routes keep their own labels, splits and backups in the project folder. A web project's labels
# live in its catalogue, where a recorded miss, a second person's confirmation and the change history are enforced.
OLDER_EDITOR = ('/api/annotations', '/api/dataset', '/api/class-rename', '/api/label-candidates', '/api/label-suggestions',
                '/api/project/update', '/api/project/labelsets', '/api/project/retention', '/api/project/compatibility')
OLDER_EDITOR_REFUSED = '웹 화면에서 관리하는 프로젝트입니다. 사진과 이름표는 웹 화면에서 변경하십시오.'


def older_editor_write(path, method, project):
    """A write through the older editor's routes into a project that the web catalogue owns."""
    from pathlib import Path
    from backend.api.v2.store import is_v2_project
    return (method in ('POST', 'PUT', 'PATCH', 'DELETE') and bool(project)
            and any(path == prefix or path.startswith(prefix + '/') for prefix in OLDER_EDITOR)
            # Copying the project elsewhere changes nothing in it.
            and not path.startswith('/api/dataset/operations/')
            and is_v2_project(Path(project['project_dir'])))


class ProjectContextMiddleware:
    """Freeze project/actor identity before the existing storage scopes run."""
    def __init__(self, app, project_app):
        self.app, self.project_app = app, project_app

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '')
        if scope['type'] not in {'http', 'websocket'} or is_catalog_metadata(path, scope.get('method')) or path == '/health' or is_v2_collection_path(path) or path.startswith('/api/accounts/') or (path.startswith('/api/local-host/') and getattr(self.project_app.state,'local_host',None) is not None) or scope.get('method') == 'OPTIONS':
            return await self.app(scope, receive, send)
        scope.setdefault('app', self.project_app)
        state = scope.setdefault('state', {})
        registry = self.project_app.state.context_registry
        account = state.get('account_user')
        selection = path in {'/api/project/create', '/api/project/open', '/api/project/restore'}
        # /api/v2 names its project in the path; client project/context headers are ignored there (backend/api/v2/scope.py).
        v2_project = v2_path_project_id(path) if scope['type'] == 'http' else None
        async def readable(project, unread=False):
            """Only people who may open the project learn more than that it was not found. ``unread`` is the answer while
            the settings that say who may cannot be read."""
            if not state.get('team_actor'):
                return True
            from backend.api.v2.access import visible
            from backend.api.v2.errors import ApiV2Error
            from starlette.concurrency import run_in_threadpool
            if project['id'] != v2_project:
                return False
            try:
                return await run_in_threadpool(visible, project, state['team_actor'])
            except ApiV2Error:
                return unread   # True: access.enforce answers with the reason
        async def reject(exc):
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            elif v2_project is not None:
                from backend.api.v2.scope import refused_project
                from starlette.concurrency import run_in_threadpool
                try:
                    from backend.api.routes_project import IncompleteProject
                    if isinstance(exc, IncompleteProject) and await readable(exc.project):
                        status, body = exc.status_code, dict(code="project_incomplete", message=exc.detail)
                    else:
                        status, body = await run_in_threadpool(refused_project, registry, v2_project, state.get('team_actor'), exc)
                except sqlite3.OperationalError as error:
                    response = await self.project_app.exception_handlers[sqlite3.OperationalError](Request(scope), error)
                    return await response(scope, receive, send)
                await JSONResponse(body, status_code=status)(scope, receive, send)
            else:
                await JSONResponse({'detail': exc.detail}, status_code=exc.status_code)(scope, receive, send)
        try:
            headers = Headers(scope=scope)
            if v2_project == '':
                raise HTTPException(404, 'Unknown project')
            explicit = None if v2_project is not None else declared_context(headers, query_string=scope.get('query_string') if scope['type']=='websocket' else None)
            validated_local=state.get('local_project_context')
            if explicit and ((account and explicit.workspace_id != registry.workspace_id and explicit != validated_local)
                             or explicit.actor_id != (account['id'] if account else registry.local_actor_id)
                             or explicit.mode != ('team' if account else 'local')):
                raise HTTPException(403, 'Explicit context does not match the authenticated workspace actor')
            project = state.get('scoped_project')
            if not selection:
                if v2_project is not None and project is not None and project.get('id') != v2_project:
                    raise HTTPException(404, 'Project of the path is not the authorized project')
                if project is None:
                    identifier = v2_project or (explicit.project_id if explicit else headers.get('x-vision-project'))
                    project = registry.local_project(identifier, HTTPConnection(scope),workspace_id=explicit.workspace_id if explicit else None) if identifier else get_current_project(HTTPConnection(scope))
                if v2_project and state.get('team_actor'):
                    from backend.api.v2.access import visible
                    from backend.api.v2.errors import ApiV2Error
                    from starlette.concurrency import run_in_threadpool
                    try:
                        seen = await run_in_threadpool(visible, project, state['team_actor'])
                    except sqlite3.OperationalError as exc:
                        # This access check runs outside FastAPI's exception middleware.
                        response = await self.project_app.exception_handlers[sqlite3.OperationalError](Request(scope), exc)
                        return await response(scope, receive, send)
                    except ApiV2Error:
                        seen = True  # its settings cannot be read: access.enforce answers with the reason
                    if not seen:
                        raise HTTPException(404, 'Unknown project')
                if explicit and explicit.project_id != project['id']:
                    raise HTTPException(403, 'Explicit context project is not authorized')
                if scope['type'] == 'http' and v2_project is None and older_editor_write(path, scope.get('method'), project):
                    raise HTTPException(409, OLDER_EDITOR_REFUSED)
                registry.register_project(project)
                state['scoped_project'] = project
                state['project_context'] = validated_local or registry.context(project, account)
                if explicit and explicit.workspace_id != state['project_context'].workspace_id:
                    raise HTTPException(403, 'Explicit workspace context does not identify this project location')
        except HTTPException as exc:
            return await reject(exc)
        if v2_project:
            from backend.api.v2 import scope as v2_scope, unstarted
            unstarted.works(Path(project['project_dir']) / 'v2', v2_scope.PROJECT_FILE)
        token = current_project_context.set(state.get('project_context'))
        from backend.engine.local_trace import begin_request_trace
        trace_observation = begin_request_trace(scope)
        trace_status = None
        trace_failed = False
        trace_cancelled = False
        held_start = None
        selected_body = bytearray()
        async def emit_start(message):
            nonlocal trace_status
            trace_status = message.get('status')
            context = state.get('project_context')
            if context and v2_project is None:
                import json
                message = {**message, 'headers': [*message.get('headers', []),
                    (b'x-vision-context', json.dumps(context.model_dump(), separators=(',', ':')).encode('ascii'))]}
            await send(message)
        async def contextual_send(message):
            nonlocal held_start
            if selection and message['type'] == 'http.response.start':
                held_start = message
                return
            if selection and message['type'] == 'http.response.body':
                selected_body.extend(message.get('body', b''))
                if message.get('more_body'):
                    return
                if held_start and held_start['status'] < 300:
                    import json
                    selected = json.loads(selected_body)
                    try:
                        registry.register_project(selected)
                    except HTTPException as exc:
                        return await reject(exc)
                    state['project_context'] = registry.context(selected, account)
                if held_start:
                    await emit_start(held_start)
                return await send({**message, 'body': bytes(selected_body)})
            if message['type'] == 'http.response.start':
                return await emit_start(message)
            await send(message)
        try:
            await self.app(scope, receive, contextual_send)
        except BaseException as cause:
            trace_failed = True
            trace_cancelled = isinstance(cause, asyncio.CancelledError)
            raise
        finally:
            if trace_observation is not None:
                trace_observation.end('cancelled' if trace_cancelled else 'error' if trace_failed or trace_status is None or trace_status >= 400 else 'ok', trace_status)
            current_project_context.reset(token)




class DesktopApiAuthMiddleware:
    """Require the Electron process capability for HTTP and WebSocket API access."""

    def __init__(self, app: ASGIApp, api_token: str):
        self.app = app
        self.api_token = api_token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        scope_type = scope["type"]
        if scope_type not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        if scope_type == "http" and (scope.get("method") == "OPTIONS" or scope.get("path") == "/health"):
            await self.app(scope, receive, send)
            return
        provided_token = Headers(scope=scope).get("x-vision-token", "")
        if not secrets.compare_digest(provided_token, self.api_token):
            if scope_type == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                await JSONResponse({"detail": "Desktop session authorization required"}, status_code=401)(
                    scope, receive, send,
                )
            return
        await self.app(scope, receive, send)




class ProjectStorageScopeMiddleware:
    """Carry the authenticated project's label and split roots through routes."""

    def __init__(self, app: ASGIApp, project_app: FastAPI):
        self.app = app
        self.project_app = project_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or is_catalog_metadata(scope.get('path',''), scope.get('method')) or is_v2_collection_path(scope.get('path','')) or scope.get('path','').startswith('/api/accounts/') or (scope.get('path','').startswith('/api/local-host/') and getattr(self.project_app.state,'local_host',None) is not None) or scope.get("path") in {
            "/health", "/api/project/create", "/api/project/open",
            "/api/project/compatibility/preview", "/api/project/compatibility/apply",
            "/api/project/compatibility/recover", "/api/project/compatibility/global-preview",
        }:
            await self.app(scope, receive, send)
            return
        scope.setdefault("app", self.project_app)
        project = get_current_project(Request(scope))
        if scope["method"] in ("POST", "PUT", "PATCH", "DELETE") and scope["path"].startswith("/api/v2/projects/"):
            from backend.api.v2.lifecycle import ADMISSION_PATHS, check_space, ApiV2Error
            if ADMISSION_PATHS[scope["method"]].fullmatch(scope["path"]):
                try:
                    check_space(project["project_dir"])
                except ApiV2Error as exc:
                    response = await self.project_app.exception_handlers[ApiV2Error](Request(scope), exc)
                    await response(scope, receive, send)
                    return
        project_token = set_request_project_root(Path(project["project_dir"]))
        from backend.engine.annotation_storage import set_request_shared_scope,reset_request_shared_scope
        shared_token=set_request_shared_scope(bool(scope.get('state',{}).get('account_user')))
        annotation_token = set_request_annotation_root(Path(project["annotations_dir"]))
        split_token = set_request_split_root(Path(project["dataset_dir"]) / "splits")
        try:
            await self.app(scope, receive, send)
        finally:
            reset_request_split_root(split_token)
            reset_request_annotation_root(annotation_token)
            reset_request_project_root(project_token)
            reset_request_shared_scope(shared_token)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from backend.engine.global_store_paths import startup_admission
    from backend.server_lock import only_server
    with startup_admission():
        # A second server on the same projects folder must not get as far as recovering its work.
        async with only_server(app.state.project_dir):
            line_records.refuse(None, projects=app.state.project_dir)   # what came in since the application was made
            line_records.remember(app.state.project_dir)
            async with _admitted_lifespan(app):yield


INSPECTION_SHUTDOWN_SECONDS = 5


@asynccontextmanager
async def _admitted_lifespan(app: FastAPI):
    """Lifespan context manager orchestrating clean startup and shutdown sequences."""
    from backend.api.routes_workers import stop_for_shutdown as stop_worker_preflight
    from backend.api.v2 import evaluation_newness, inspection_writes
    if hasattr(app.state, "inspection_shutdown") and app.state.inspection_shutdown.is_set():
        inspection_writes.start(app)  # a second lifespan needs a fresh admission gate
    index_fill = None
    try:
        # Startup may partially recover workers before a failure or supervisor
        # EOF. Cleanup must also run when the suspended lifespan is finalized
        # without Uvicorn's normal shutdown notification.
        loop = asyncio.get_running_loop()
        broadcaster.start(loop)
        from backend.engine.local_training_worker import recover_local_jobs
        recover_local_jobs(training_job_manager)
        from backend.api.v2 import prelabel, search_jobs
        app.state.search_shutdown = False
        prelabel.recover(app)
        from backend.api.v2 import inspection
        if hasattr(app.state, "project_dir"):
            from backend.api.v2 import designation, drift_watch, inspection_retention, line_originals, upgrade_comparisons
            # Before any search or watch resumes: projects from before the explicit 운영 모델 contract are migrated.
            designation.migrate_all(app)
            search_jobs.recover(app)
            # The drift watch looks at every project first. Until its look every input is closed (drift_gate), and the
            # inspections that resume below would send their photos to people. Other projects' looks go on beside this.
            drift_watch.dispatch(app).wait(drift_watch.START_WAIT)
            inspection.recover_watches(app)
            inspection_retention.start(app)
            if release_gate.line():
                line_originals.start(app)
            evaluation_newness.start_reader(app)
            upgrade_comparisons.start(app)
            from backend.api.v2 import server_care
            server_care.recover(app)
            inspection.decision_records.dispatch(app)
            # Away from the delivery loop: a busy inspection or an output folder that does not answer
            # must not hold up the alerts.
            inspection.carried.follow_up(app)
            # Photos stored without a pixel hash get one, so copies of them are recognized by pixels too.
            from backend.api.v2 import duplicate_labels
            duplicate_labels.start_filling(app)
            # The first start after an update reads the stored evaluations of a project once more.
            from backend.api.v2 import missed_evidence
            missed_evidence.start_reading(app)
            # What the first save of a label would have to compare from the beginning.
            from backend.api.v2 import input_answers
            input_answers.prepare_all(app)
            from backend.api.v2 import operation_trends
            index_fill = operation_trends.start_filling(app)
        from backend.api.routes_dataset_imports import recover_imports_at_startup
        recover_imports_at_startup(app)
        from backend.engine.worker_preflight import sweep_stale_runs
        # Only stale preflight folders of this installation are swept.
        threading.Thread(target=sweep_stale_runs, name="PreflightRunSweep", daemon=True).start()
        from backend import site_time; site_time.warn_unset()
        logger.info("Vision AI Studio backend daemon initialized (v%s).", VERSION)
        yield
    finally:
        if hasattr(app.state, "inspection_writes"):
            until = time.monotonic() + INSPECTION_SHUTDOWN_SECONDS
            app.state.inspection_writes.close(until)
            evaluation_newness.stop_reader(app)
            # The delivery, mail, retention and follow-up loops open project stores. Give the pass they
            # are in a moment to end, so nothing of this service touches a store after it has stopped.
            for worker in getattr(app.state, "inspection_threads", ()):
                worker.join(max(0, until - time.monotonic()))
            if index_fill is not None:
                index_fill.join()  # Never report a stopped service with an index transaction still in flight.
            app.state.inspection_threads = []
            # Repeats still to be returned stay queued in the ledger and are returned at the next start.
            from backend.api.v2 import carried, evaluation_orientation
            carried.idle(max(0, until - time.monotonic()), drop=True)
            evaluation_orientation.idle(max(0, until - time.monotonic()), drop=True)
        app.state.search_shutdown = True
        logger.info("Initiating Vision AI Studio backend shutdown...")
        try:
            # Detach owned jobs for reattachment; do not terminate training.
            training_job_manager.detach_all_for_shutdown()
        finally:
            try:
                # A preflight is stopped through its owned handle, not a PID.
                stop_worker_preflight()
            finally:
                try:
                    await broadcaster.shutdown()
                finally:
                    clear_device_cache()
        logger.info("Shutdown cleanup complete.")


class SharedSecurityHeaders:
    """Browser hardening for a shared server's responses: no MIME sniffing, framing or referrer leaks.

    It wraps the whole application where the server starts, outside FastAPI's own middleware stack, whose
    exact layout the owned-request observers check; refusals from the layers inside carry the headers too."""

    HEADERS = (
        (b'x-content-type-options', b'nosniff'),
        (b'x-frame-options', b'DENY'),
        (b'referrer-policy', b'no-referrer'),
    )
    NAMES = frozenset(name for name, _ in HEADERS)

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)

        async def secured(message):
            if message['type'] == 'http.response.start':
                headers = [(name, value) for name, value in message.get('headers', []) if name.lower() not in self.NAMES]
                # A route's own policy (the report viewer's sandbox) is kept as it is.
                if not any(name.lower() == b'content-security-policy' for name, _ in headers):
                    headers.append((b'content-security-policy', b"frame-ancestors 'none'"))
                message = {**message, 'headers': [*headers, *self.HEADERS]}
            await send(message)
        await self.app(scope, receive, secured)


def served_app(app: FastAPI):
    """The ASGI application the server runs: a shared server adds its browser security headers."""
    return SharedSecurityHeaders(app) if app.state.accounts is not None else app


def create_app(project_dir: Optional[str] = None, shared_auth_dir: Optional[str] = None) -> FastAPI:
    line_records.refuse(None, projects=project_dir or ROOT_DIR / "projects")
    from backend.engine.global_store_paths import startup_admission,validate_startup_scopes
    with startup_admission():
        validate_startup_scopes(project_dir or ROOT_DIR/'projects',shared_auth_dir)
        return _admitted_create_app(project_dir,shared_auth_dir)


def _admitted_create_app(project_dir: Optional[str] = None, shared_auth_dir: Optional[str] = None) -> FastAPI:
    """Factory creating and configuring the FastAPI application."""
    app = FastAPI(
        title="Vision AI Studio Backend",
        version=VERSION,
        lifespan=lifespan,
    )

    # Store project base directory in app state
    p_dir = Path(project_dir) if project_dir else (ROOT_DIR / "projects")
    p_dir.mkdir(parents=True, exist_ok=True)
    from backend.api.v2 import inspection_writes
    inspection_writes.start(app)
    app.state.project_dir = p_dir
    from backend.api.v2.inspection_folders import validate_startup
    validate_startup(app)
    app.state.context_registry = ContextRegistry(p_dir)

    # The Electron supervisor provides a fresh capability for each daemon process.
    # Standalone invocations generate one too, so a missing environment variable
    # never silently disables API authorization.
    app.state.api_token = os.environ.get("VISION_AI_STUDIO_API_TOKEN") or secrets.token_urlsafe(32)
    from backend.engine.shared_accounts import AccountStore
    app.state.accounts=AccountStore(Path(shared_auth_dir)/'accounts.sqlite') if shared_auth_dir else None
    from backend.engine.migration_guard import ProjectMaintenanceMiddleware
    from backend.api.v2.evaluation_jobs import PageRequests
    app.add_middleware(ProjectMaintenanceMiddleware, project_app=app)
    app.add_middleware(ProjectStorageScopeMiddleware, project_app=app)
    app.add_middleware(ProjectContextMiddleware, project_app=app)
    app.add_middleware(PageRequests)  # include the first team access check in the reading budget
    if app.state.accounts is not None:
        from backend.api.shared_authorization import SharedAuthorizationMiddleware
        app.add_middleware(SharedAuthorizationMiddleware,project_app=app)
    else:
        app.add_middleware(DesktopApiAuthMiddleware, api_token=app.state.api_token)

    # CORS is outermost so permitted renderers can read authentication errors.
    # "null" is needed by packaged file://, but the process token still gates it.
    cors_options = {
        "allow_origins": ["http://127.0.0.1:5173", "http://localhost:5173", "null"],
        "allow_credentials": False,
        "allow_methods": ["*"],
        "allow_headers": ["Content-Type", "X-Vision-Token", "Authorization", "X-Vision-Project", "X-Vision-Context", "traceparent", "X-Vision-Trace-Scope", "X-Modu-Timezone"],
        "expose_headers": ["X-Vision-Context"],
    }
    configured_origins = os.environ.get("MODU_BROWSER_ORIGINS", "")
    if configured_origins:
        import json
        from backend.contracts.authentication import configure_browser_origins
        try:
            origins = json.loads(configured_origins)
            if not isinstance(origins, list) or any(
                not isinstance(origin, str) or "*" in origin for origin in origins
            ):
                raise ValueError("Expected an array of exact origins")
            from urllib.parse import urlsplit
            for origin in origins:
                authority = urlsplit(origin)
                # Accessing port validates its syntax and range.
                _ = authority.port
                if authority.netloc.endswith(":"):
                    raise ValueError("Origin port must not be empty")
            if origins:
                cors_options = configure_browser_origins(app, origins)
        except (ValueError, TypeError) as exc:
            raise ValueError("MODU_BROWSER_ORIGINS must be a JSON array of exact HTTPS origins") from exc
    app.add_middleware(CORSMiddleware, **cors_options)
    from backend.api.read_requests import ReadRequestMiddleware
    app.add_middleware(ReadRequestMiddleware)

    # A health readback is data only and uses the existing process capability.
    # Health check endpoint strictly conforming to PROJECT.md line 144
    @app.get("/health")
    def health_check(request: Request):
        dev = get_device()
        info = get_device_info(dev)
        result = {
            "status": "ok",
            "version": VERSION,
            "device": info.device_type,  # "mps" | "cuda" | "cpu"
            "device_name": info.device_name,
            "is_accelerated": info.is_accelerated,
            "torch_version": info.torch_version,
        }
        return result

    # Error catalog endpoints
    @app.get('/api/context')
    def request_context(request: Request):
        return {'version': 1, 'project_context': get_project_context(request).model_dump()}

    @app.post('/api/context/artifacts')
    def register_artifact(body: ArtifactRegistration, request: Request):
        context = get_project_context(request)
        ref = app.state.context_registry.register_artifact(get_current_project(request), body)
        return {'project_context': context.model_dump(), 'artifact_ref': ref.model_dump()}

    @app.get('/api/context/artifacts/{artifact_id}')
    def artifact_reference(request: Request, artifact_id: str = ApiPath(pattern=r'^[A-Za-z0-9_.:-]{1,128}$'), revision: int = Query(gt=0), sha256: str = Query(pattern=r'^[a-f0-9]{64}$')):
        ref = ArtifactRef(id=artifact_id, revision=revision, sha256=sha256)
        app.state.context_registry.resolve_artifact(get_current_project(request), ref)
        return {'project_context': get_project_context(request).model_dump(), 'artifact_ref': ref.model_dump()}

    @app.get('/api/context/artifacts/{artifact_id}/content')
    def artifact_content(request: Request, artifact_id: str = ApiPath(pattern=r'^[A-Za-z0-9_.:-]{1,128}$'), revision: int = Query(gt=0), sha256: str = Query(pattern=r'^[a-f0-9]{64}$')):
        import hashlib
        ref = ArtifactRef(id=artifact_id, revision=revision, sha256=sha256)
        path = app.state.context_registry.resolve_artifact(get_current_project(request), ref)
        # Return the verified bytes, rather than reopening a mutable path after
        # verification. Large artifact streaming belongs to S1-06's store.
        with path.open('rb') as handle:
            content = handle.read(64 * 1024 * 1024 + 1)
        if len(content) > 64 * 1024 * 1024:
            raise HTTPException(413, 'Artifact exceeds the context content limit (64 MiB)')
        if hashlib.sha256(content).hexdigest() != ref.sha256:
            raise HTTPException(409, 'Artifact content changed during read')
        return Response(content, media_type='application/octet-stream', headers={'ETag': '"' + ref.sha256 + '"'})

    @app.get("/api/errors")
    def list_error_catalog():
        """Lists all registered industrial error catalog definitions."""
        return {"errors": list(get_all_errors().values())}

    @app.get("/api/errors/{code}")
    def get_error_by_code(code: str):
        """Retrieves specific error definition by code (e.g. ERR_001)."""
        item = get_error(code)
        if not item:
            raise HTTPException(status_code=404, detail=f"Error code '{code}' not found in catalog")
        return item

    # Register all modular routers
    app.include_router(artifacts_router)
    app.include_router(project_router)
    app.include_router(project_preferences_router)
    app.include_router(accounts_router)
    app.include_router(mask_exchange_router)
    app.include_router(class_rename_router)
    app.include_router(compute_router)
    app.include_router(dataset_router)
    app.include_router(dataset_imports_router)
    app.include_router(image_library_router)
    app.include_router(job_events_router)
    app.include_router(dataset_versions_router)
    app.include_router(dataset_metadata_router)
    app.include_router(dataset_format_router)
    app.include_router(annotation_router)
    app.include_router(label_suggestions_router)
    app.include_router(label_candidates_router)
    app.include_router(training_engine_router)
    app.include_router(training_router)
    app.include_router(evaluation_router)
    app.include_router(evaluation_history_router)
    app.include_router(model_deployments_router)
    app.include_router(automated_training_router)
    app.include_router(geometry_router)
    app.include_router(model_catalog_router)
    app.include_router(model_execution_router)
    app.include_router(workers_router)
    app.include_router(onboarding_router)
    app.include_router(provenance_router)
    app.include_router(data_workbench_router)
    app.include_router(team_data_router)
    app.include_router(flow_workspace_router)
    app.include_router(flow_evaluation_router)
    app.include_router(image_truth_router)
    app.include_router(training_workspace_router)
    app.include_router(product_delivery_router)
    app.include_router(flowchart_router)
    app.include_router(inspections_router)
    app.include_router(export_router)
    app.include_router(report_router)
    app.include_router(local_trace_router)
    app.include_router(telemetry_router)
    app.include_router(automation_router)
    from fastapi import Depends
    from backend.api.v2.access import enforce
    app.include_router(v2_router, dependencies=[Depends(enforce)])
    install_v2_error_handlers(app)

    return app


def parse_args():
    parser = argparse.ArgumentParser(description="Vision AI Studio Backend Daemon")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Host interface to bind")
    parser.add_argument("--port", type=int, default=8000, help="Port to bind (0 for ephemeral)")
    parser.add_argument('--shared-auth-dir',type=str,default=None,help='Enable authenticated shared-project server using owned account storage')
    parser.add_argument(
        "--project-dir",
        type=str,
        default=str(ROOT_DIR / "projects"),
        help="Base directory for project workspaces",
    )
    parser.add_argument(
        "--log-level", type=str, default="info", help="Log level (debug, info, warning, error)"
    )
    parser.add_argument(
        "--device", type=str, default="auto", help="Compute device override (mps, cuda, cpu, auto)"
    )
    return parser.parse_args()


class _DesktopServer(uvicorn.Server):
    async def startup(self, sockets=None) -> None:
        await super().startup(sockets=sockets)
        if self.started and self.should_exit:
            # Uvicorn returns directly after startup when an early stop is
            # pending. Finish shutdown before it re-raises a captured signal.
            await self.shutdown(sockets=sockets)


def run_server():
    args = parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))

    app = create_app(project_dir=args.project_dir,shared_auth_dir=args.shared_auth_dir)
    app.state.device_preference = args.device  # read by /api/v2, which chooses the device on the server side

    # Ephemeral or Static Port Socket Allocation
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((args.host, args.port))
    actual_port = sock.getsockname()[1]

    # Machine-parseable output for Electron Supervisor
    print(f"VISION_AI_STUDIO_PORT={actual_port}", flush=True)
    logger.info("Bound to http://%s:%d (PID %d)", args.host, actual_port, os.getpid())

    config = uvicorn.Config(
        app=served_app(app),
        log_level=args.log_level.lower(),
        access_log=False,
    )
    server = _DesktopServer(config=config)

    if os.environ.get(STOP_ON_STDIN_EOF) == "1":
        threading.Thread(target=_stop_when_stdin_closes, args=(server,), name="StopOnStdinEOF", daemon=True).start()

    try:
        server.run(sockets=[sock])
    finally:
        sock.close()


# The desktop supervisor keeps this process's stdin open and closes it to ask for a graceful stop (when the app itself
# exits, its exit hook stops this process outright instead). On Windows a stop signal from Electron terminates the
# process outright, so this is the stop that runs the shutdown sequence there; it is opt-in because a server started
# from a shell may have no stdin at all.
STOP_ON_STDIN_EOF = "VISION_AI_STUDIO_STOP_ON_STDIN_EOF"


def _stop_when_stdin_closes(server) -> None:
    try:
        # The raw descriptor, not sys.stdin: a daemon thread blocked in a buffered read holds a lock that interpreter
        # shutdown would then wait for.
        while os.read(0, 65536):
            pass
    except OSError:
        pass  # a broken pipe also means the supervisor is gone
    logger.info("The supervisor closed stdin; detaching owned training and triggering exit...")
    try:
        training_job_manager.detach_all_for_shutdown()
    finally:  # a failed detach (a locked database) never loses the stop request
        server.should_exit = True


def main():
    """Run the original CLI dispatch through the canonical module instance."""
    run_server()


if __name__ == "__main__":
    main()
