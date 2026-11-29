"""EviBot L4 统一任务控制、启动预检与本地 HTTP/JSON 控制服务。"""

from .http_server import InspectionHttpServer, build_control_handler
from .report_html import render_report_html
from .preflight import (
    build_simulated_iot_backend,
    filter_checklist_items,
    load_algorithm_config,
    load_checklist_items,
    parse_item_ids,
    validate_agent_preflight,
    wait_for_sensors,
)
from .task_manager import (
    ControlActionResult,
    TaskConfig,
    TaskController,
    TaskState,
    summarize_records,
)

__all__ = [
    "ControlActionResult",
    "InspectionHttpServer",
    "TaskConfig",
    "TaskController",
    "TaskState",
    "build_control_handler",
    "build_simulated_iot_backend",
    "filter_checklist_items",
    "load_algorithm_config",
    "load_checklist_items",
    "parse_item_ids",
    "render_report_html",
    "summarize_records",
    "validate_agent_preflight",
    "wait_for_sensors",
]
