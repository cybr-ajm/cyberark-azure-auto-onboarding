"""Azure Functions v2 entry point for CyberArk Cloud Onboarding.

Registers two Event Grid triggers:
  - ``cyberark_vm_created``: fires on Microsoft.Resources.ResourceWriteSuccess
  - ``cyberark_vm_deleted``: fires on Microsoft.Resources.ResourceDeleteSuccess

Both triggers filter to ``Microsoft.Compute/virtualMachines`` before dispatching
to the appropriate handler.

Configuration is loaded once at cold-start and reused across warm invocations.
"""
from __future__ import annotations

import logging
import os

import azure.functions as func

from .handlers.offboard import handle_vm_deleted
from .handlers.onboard import handle_vm_created
from .shared.config import load_config
from .shared.exceptions import ConfigurationError

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

# ── App initialisation ─────────────────────────────────────────────────────────
app = func.FunctionApp()

# Load config at module load (cold start) so errors surface early.
# Azure Functions logs the exception and marks the function as failed.
try:
    _config = load_config()
    logger.info("Configuration loaded successfully (deployment_type=%s)", _config.deployment_type)
except ConfigurationError as _cfg_exc:
    logger.critical("Configuration error at startup: %s", _cfg_exc)
    raise

# ── Constants ──────────────────────────────────────────────────────────────────
_VM_RESOURCE_TYPE = "microsoft.compute/virtualmachines"
_EVENT_WRITE_SUCCESS = "Microsoft.Resources.ResourceWriteSuccess"
_EVENT_DELETE_SUCCESS = "Microsoft.Resources.ResourceDeleteSuccess"


# ── Triggers ───────────────────────────────────────────────────────────────────

@app.event_grid_trigger(arg_name="event")
def cyberark_vm_created(event: func.EventGridEvent) -> None:
    """Handle Azure VM creation events.

    Triggered by:
        Event type : Microsoft.Resources.ResourceWriteSuccess
        Resource   : Microsoft.Compute/virtualMachines
    """
    event_type: str = event.event_type or ""
    event_data: dict = event.get_json()  # type: ignore[assignment]

    logger.info("Received event type=%s id=%s", event_type, event.id)

    if event_type != _EVENT_WRITE_SUCCESS:
        logger.debug("Ignoring event type '%s' (not a write success)", event_type)
        return

    resource_uri: str = event_data.get("resourceUri", "")
    if _VM_RESOURCE_TYPE not in resource_uri.lower():
        logger.debug("Ignoring non-VM resource: %s", resource_uri)
        return

    try:
        handle_vm_created(event_data, _config)
    except Exception as exc:
        logger.exception("Unhandled error in cyberark_vm_created for event %s: %s", event.id, exc)
        raise  # Re-raise so Azure Functions marks the invocation as failed


@app.event_grid_trigger(arg_name="event")
def cyberark_vm_deleted(event: func.EventGridEvent) -> None:
    """Handle Azure VM deletion events.

    Triggered by:
        Event type : Microsoft.Resources.ResourceDeleteSuccess
        Resource   : Microsoft.Compute/virtualMachines
    """
    event_type: str = event.event_type or ""
    event_data: dict = event.get_json()  # type: ignore[assignment]

    logger.info("Received event type=%s id=%s", event_type, event.id)

    if event_type != _EVENT_DELETE_SUCCESS:
        logger.debug("Ignoring event type '%s' (not a delete success)", event_type)
        return

    resource_uri: str = event_data.get("resourceUri", "")
    if _VM_RESOURCE_TYPE not in resource_uri.lower():
        logger.debug("Ignoring non-VM resource: %s", resource_uri)
        return

    try:
        handle_vm_deleted(event_data, _config)
    except Exception as exc:
        logger.exception("Unhandled error in cyberark_vm_deleted for event %s: %s", event.id, exc)
        raise
