"""Observability and monitoring system."""

import json
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from uuid import UUID

import structlog
from prometheus_client import Counter, Histogram, Gauge, start_http_server

from models import Workflow, ApprovalRequest, EventLog, WorkflowStatus, ApprovalStatus, EventType
from database import get_db_session


# Prometheus metrics
workflow_counter = Counter('workflows_total', 'Total number of workflows', ['status'])
approval_counter = Counter('approvals_total', 'Total number of approval requests', ['status', 'channel'])
approval_duration = Histogram('approval_duration_seconds', 'Time taken for approval responses')
workflow_duration = Histogram('workflow_duration_seconds', 'Time taken for workflow completion')
active_workflows = Gauge('active_workflows', 'Number of active workflows')
pending_approvals = Gauge('pending_approvals', 'Number of pending approval requests')


# Structured logging setup
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer()
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()


class MetricsCollector:
    """Collects and exposes system metrics."""
    
    def __init__(self):
        self.start_time = time.time()
    
    def record_workflow_created(self, workflow: Workflow):
        """Record workflow creation."""
        workflow_counter.labels(status=workflow.status.value).inc()
        active_workflows.inc()
        logger.info("workflow_created", workflow_id=str(workflow.id), status=workflow.status.value)
    
    def record_workflow_completed(self, workflow: Workflow):
        """Record workflow completion."""
        workflow_counter.labels(status=workflow.status.value).inc()
        active_workflows.dec()
        
        if workflow.completed_at:
            duration = (workflow.completed_at - workflow.created_at).total_seconds()
            workflow_duration.observe(duration)
        
        logger.info("workflow_completed", workflow_id=str(workflow.id), status=workflow.status.value)
    
    def record_approval_requested(self, approval_request: ApprovalRequest):
        """Record approval request."""
        approval_counter.labels(
            status=approval_request.status.value,
            channel=approval_request.channel.value
        ).inc()
        pending_approvals.inc()
        
        logger.info(
            "approval_requested",
            approval_request_id=str(approval_request.id),
            workflow_id=str(approval_request.workflow_id),
            channel=approval_request.channel.value
        )
    
    def record_approval_response(self, approval_request: ApprovalRequest):
        """Record approval response."""
        approval_counter.labels(
            status=approval_request.status.value,
            channel=approval_request.channel.value
        ).inc()
        pending_approvals.dec()
        
        if approval_request.approved_at:
            duration = (approval_request.approved_at - approval_request.created_at).total_seconds()
            approval_duration.observe(duration)
        
        logger.info(
            "approval_response",
            approval_request_id=str(approval_request.id),
            workflow_id=str(approval_request.workflow_id),
            status=approval_request.status.value
        )
    
    def get_system_metrics(self) -> Dict[str, Any]:
        """Get current system metrics."""
        db = get_db_session()
        try:
            # Workflow metrics
            total_workflows = db.query(Workflow).count()
            active_workflow_count = db.query(Workflow).filter(
                Workflow.status.in_([
                    WorkflowStatus.RUNNING,
                    WorkflowStatus.WAITING_FOR_APPROVAL
                ])
            ).count()
            
            # Approval metrics
            total_approvals = db.query(ApprovalRequest).count()
            pending_approval_count = db.query(ApprovalRequest).filter(
                ApprovalRequest.status == ApprovalStatus.PENDING
            ).count()
            
            # Recent activity
            recent_workflows = db.query(Workflow).filter(
                Workflow.created_at >= datetime.utcnow() - timedelta(hours=24)
            ).count()
            
            recent_approvals = db.query(ApprovalRequest).filter(
                ApprovalRequest.created_at >= datetime.utcnow() - timedelta(hours=24)
            ).count()
            
            return {
                "system_uptime_seconds": time.time() - self.start_time,
                "workflows": {
                    "total": total_workflows,
                    "active": active_workflow_count,
                    "recent_24h": recent_workflows
                },
                "approvals": {
                    "total": total_approvals,
                    "pending": pending_approval_count,
                    "recent_24h": recent_approvals
                }
            }
        finally:
            db.close()


class EventTracer:
    """Traces events and provides audit trail."""
    
    def __init__(self):
        self.traces: Dict[str, List[Dict[str, Any]]] = {}
    
    def start_trace(self, trace_id: str, operation: str, context: Dict[str, Any] = None):
        """Start a new trace."""
        if trace_id not in self.traces:
            self.traces[trace_id] = []
        
        self.traces[trace_id].append({
            "operation": operation,
            "start_time": datetime.utcnow().isoformat(),
            "context": context or {},
            "status": "started"
        })
        
        logger.info("trace_started", trace_id=trace_id, operation=operation, context=context)
    
    def add_span(self, trace_id: str, operation: str, context: Dict[str, Any] = None):
        """Add a span to an existing trace."""
        if trace_id not in self.traces:
            self.traces[trace_id] = []
        
        self.traces[trace_id].append({
            "operation": operation,
            "timestamp": datetime.utcnow().isoformat(),
            "context": context or {},
            "status": "span"
        })
        
        logger.info("trace_span", trace_id=trace_id, operation=operation, context=context)
    
    def end_trace(self, trace_id: str, status: str = "completed", context: Dict[str, Any] = None):
        """End a trace."""
        if trace_id not in self.traces:
            self.traces[trace_id] = []
        
        self.traces[trace_id].append({
            "operation": "trace_end",
            "end_time": datetime.utcnow().isoformat(),
            "context": context or {},
            "status": status
        })
        
        logger.info("trace_ended", trace_id=trace_id, status=status, context=context)
    
    def get_trace(self, trace_id: str) -> List[Dict[str, Any]]:
        """Get a complete trace."""
        return self.traces.get(trace_id, [])
    
    def cleanup_old_traces(self, max_age_hours: int = 24):
        """Clean up old traces."""
        cutoff_time = datetime.utcnow() - timedelta(hours=max_age_hours)
        
        for trace_id, spans in list(self.traces.items()):
            if spans and spans[0].get("start_time"):
                start_time = datetime.fromisoformat(spans[0]["start_time"])
                if start_time < cutoff_time:
                    del self.traces[trace_id]


class AuditLogger:
    """Audit logging for compliance and debugging."""
    
    def log_workflow_action(
        self,
        action: str,
        workflow_id: UUID,
        user_id: Optional[str] = None,
        details: Dict[str, Any] = None
    ):
        """Log workflow-related actions."""
        audit_data = {
            "action": action,
            "workflow_id": str(workflow_id),
            "user_id": user_id,
            "timestamp": datetime.utcnow().isoformat(),
            "details": details or {}
        }
        
        logger.info("workflow_audit", **audit_data)
    
    def log_approval_action(
        self,
        action: str,
        approval_request_id: UUID,
        workflow_id: UUID,
        user_id: Optional[str] = None,
        details: Dict[str, Any] = None
    ):
        """Log approval-related actions."""
        audit_data = {
            "action": action,
            "approval_request_id": str(approval_request_id),
            "workflow_id": str(workflow_id),
            "user_id": user_id,
            "timestamp": datetime.utcnow().isoformat(),
            "details": details or {}
        }
        
        logger.info("approval_audit", **audit_data)
    
    def log_system_event(
        self,
        event_type: str,
        details: Dict[str, Any] = None
    ):
        """Log system-level events."""
        audit_data = {
            "event_type": event_type,
            "timestamp": datetime.utcnow().isoformat(),
            "details": details or {}
        }
        
        logger.info("system_event", **audit_data)


class ObservabilityManager:
    """Main observability manager."""
    
    def __init__(self, metrics_port: int = 8001):
        self.metrics_collector = MetricsCollector()
        self.event_tracer = EventTracer()
        self.audit_logger = AuditLogger()
        self.metrics_port = metrics_port
        self.metrics_server_started = False
    
    def start_metrics_server(self):
        """Start Prometheus metrics server."""
        if not self.metrics_server_started:
            start_http_server(self.metrics_port)
            self.metrics_server_started = True
            logger.info("metrics_server_started", port=self.metrics_port)
    
    def get_health_status(self) -> Dict[str, Any]:
        """Get system health status."""
        metrics = self.metrics_collector.get_system_metrics()
        
        # Determine overall health
        health_status = "healthy"
        if metrics["approvals"]["pending"] > 100:  # Too many pending approvals
            health_status = "warning"
        if metrics["workflows"]["active"] > 1000:  # Too many active workflows
            health_status = "warning"
        
        return {
            "status": health_status,
            "timestamp": datetime.utcnow().isoformat(),
            "metrics": metrics
        }
    
    def get_workflow_analytics(self, workflow_id: UUID) -> Dict[str, Any]:
        """Get analytics for a specific workflow."""
        db = get_db_session()
        try:
            workflow = db.query(Workflow).filter(Workflow.id == workflow_id).first()
            if not workflow:
                return {"error": "Workflow not found"}
            
            # Get approval requests for this workflow
            approvals = db.query(ApprovalRequest).filter(
                ApprovalRequest.workflow_id == workflow_id
            ).all()
            
            # Get events for this workflow
            events = db.query(EventLog).filter(
                EventLog.workflow_id == workflow_id
            ).order_by(EventLog.created_at).all()
            
            # Calculate metrics
            total_approvals = len(approvals)
            approved_count = sum(1 for a in approvals if a.status == ApprovalStatus.APPROVED)
            rejected_count = sum(1 for a in approvals if a.status == ApprovalStatus.REJECTED)
            pending_count = sum(1 for a in approvals if a.status == ApprovalStatus.PENDING)
            
            # Calculate average response time
            completed_approvals = [a for a in approvals if a.approved_at]
            avg_response_time = 0
            if completed_approvals:
                total_time = sum(
                    (a.approved_at - a.created_at).total_seconds()
                    for a in completed_approvals
                )
                avg_response_time = total_time / len(completed_approvals)
            
            return {
                "workflow_id": str(workflow_id),
                "status": workflow.status.value,
                "created_at": workflow.created_at.isoformat(),
                "updated_at": workflow.updated_at.isoformat(),
                "approvals": {
                    "total": total_approvals,
                    "approved": approved_count,
                    "rejected": rejected_count,
                    "pending": pending_count,
                    "approval_rate": (approved_count / total_approvals * 100) if total_approvals > 0 else 0,
                    "average_response_time_seconds": avg_response_time
                },
                "events": [
                    {
                        "type": event.event_type.value,
                        "timestamp": event.created_at.isoformat(),
                        "data": event.event_data
                    }
                    for event in events
                ]
            }
        finally:
            db.close()
    
    def cleanup_old_data(self):
        """Clean up old observability data."""
        self.event_tracer.cleanup_old_traces()
        logger.info("observability_cleanup_completed")


# Global observability manager
observability_manager = ObservabilityManager()
