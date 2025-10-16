"""State management system for workflows and approvals."""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from models import (
    Workflow, WorkflowStatus, ApprovalRequest, ApprovalStatus, 
    EventType, EventLog, ChannelType
)
from event_system import Event, event_bus


class StateManager:
    """Manages workflow and approval states."""
    
    def __init__(self, db: Session):
        self.db = db
    
    async def create_workflow(
        self, 
        name: str, 
        description: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
        timeout_minutes: Optional[int] = None
    ) -> Workflow:
        """Create a new workflow."""
        timeout_at = None
        if timeout_minutes:
            timeout_at = datetime.utcnow() + timedelta(minutes=timeout_minutes)
        
        workflow = Workflow(
            name=name,
            description=description,
            context=context or {},
            status=WorkflowStatus.PENDING,
            timeout_at=timeout_at
        )
        
        self.db.add(workflow)
        self.db.commit()
        self.db.refresh(workflow)
        
        # Emit workflow started event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.WORKFLOW_STARTED,
            workflow_id=workflow.id,
            data={"name": name, "description": description}
        ))
        
        return workflow
    
    async def start_workflow(self, workflow_id: UUID) -> Workflow:
        """Start a workflow execution."""
        workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not workflow:
            raise ValueError(f"Workflow {workflow_id} not found")
        
        if workflow.status != WorkflowStatus.PENDING:
            raise ValueError(f"Workflow {workflow_id} is not in pending status")
        
        workflow.status = WorkflowStatus.RUNNING
        workflow.updated_at = datetime.utcnow()
        self.db.commit()
        
        return workflow
    
    async def request_approval(
        self,
        workflow_id: UUID,
        title: str,
        description: Optional[str] = None,
        ui_schema: Optional[Dict[str, Any]] = None,
        context: Optional[Dict[str, Any]] = None,
        channel: ChannelType = ChannelType.WEB,
        channel_id: Optional[str] = None,
        timeout_minutes: Optional[int] = None
    ) -> ApprovalRequest:
        """Request approval for a workflow step."""
        workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not workflow:
            raise ValueError(f"Workflow {workflow_id} not found")
        
        if workflow.status not in [WorkflowStatus.RUNNING, WorkflowStatus.WAITING_FOR_APPROVAL]:
            raise ValueError(f"Workflow {workflow_id} is not in a state that allows approval requests")
        
        timeout_at = None
        if timeout_minutes:
            timeout_at = datetime.utcnow() + timedelta(minutes=timeout_minutes)
        
        approval_request = ApprovalRequest(
            workflow_id=workflow_id,
            title=title,
            description=description,
            ui_schema=ui_schema or {},
            context=context or {},
            channel=channel,
            channel_id=channel_id,
            timeout_at=timeout_at
        )
        
        self.db.add(approval_request)
        
        # Update workflow status
        workflow.status = WorkflowStatus.WAITING_FOR_APPROVAL
        workflow.updated_at = datetime.utcnow()
        
        self.db.commit()
        self.db.refresh(approval_request)
        
        # Emit approval requested event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.APPROVAL_REQUESTED,
            workflow_id=workflow_id,
            approval_request_id=approval_request.id,
            data={
                "title": title,
                "description": description,
                "channel": channel.value,
                "channel_id": channel_id
            }
        ))
        
        return approval_request
    
    async def respond_to_approval(
        self,
        approval_request_id: UUID,
        status: ApprovalStatus,
        feedback: Optional[str] = None,
        response_data: Optional[Dict[str, Any]] = None,
        responded_by: Optional[str] = None
    ) -> bool:
        """Respond to an approval request."""
        approval_request = self.db.query(ApprovalRequest).filter(
            ApprovalRequest.id == approval_request_id
        ).first()
        
        if not approval_request:
            raise ValueError(f"Approval request {approval_request_id} not found")
        
        if approval_request.status != ApprovalStatus.PENDING:
            raise ValueError(f"Approval request {approval_request_id} is not pending")
        
        # Update approval request
        approval_request.status = status
        approval_request.updated_at = datetime.utcnow()
        if status == ApprovalStatus.APPROVED:
            approval_request.approved_at = datetime.utcnow()
            approval_request.approved_by = responded_by
        
        # Update workflow status
        workflow = self.db.query(Workflow).filter(
            Workflow.id == approval_request.workflow_id
        ).first()
        
        if workflow:
            if status == ApprovalStatus.APPROVED:
                workflow.status = WorkflowStatus.APPROVED
            elif status == ApprovalStatus.REJECTED:
                workflow.status = WorkflowStatus.REJECTED
            workflow.updated_at = datetime.utcnow()
        
        self.db.commit()
        
        # Emit approval received event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.APPROVAL_RECEIVED,
            workflow_id=approval_request.workflow_id,
            approval_request_id=approval_request_id,
            data={
                "status": status.value,
                "feedback": feedback,
                "responded_by": responded_by
            }
        ))
        
        return True
    
    async def complete_workflow(self, workflow_id: UUID) -> Workflow:
        """Mark a workflow as completed."""
        workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not workflow:
            raise ValueError(f"Workflow {workflow_id} not found")
        
        workflow.status = WorkflowStatus.COMPLETED
        workflow.completed_at = datetime.utcnow()
        workflow.updated_at = datetime.utcnow()
        
        self.db.commit()
        
        # Emit workflow completed event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.WORKFLOW_COMPLETED,
            workflow_id=workflow_id,
            data={"completed_at": workflow.completed_at.isoformat()}
        ))
        
        return workflow
    
    async def rollback_workflow(
        self, 
        workflow_id: UUID, 
        reason: Optional[str] = None
    ) -> Workflow:
        """Rollback a workflow to a previous state."""
        workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not workflow:
            raise ValueError(f"Workflow {workflow_id} not found")
        
        # Determine rollback state based on current status
        if workflow.status == WorkflowStatus.WAITING_FOR_APPROVAL:
            workflow.status = WorkflowStatus.RUNNING
        elif workflow.status in [WorkflowStatus.APPROVED, WorkflowStatus.REJECTED]:
            workflow.status = WorkflowStatus.RUNNING
        else:
            workflow.status = WorkflowStatus.ROLLED_BACK
        
        workflow.updated_at = datetime.utcnow()
        
        # Cancel any pending approval requests
        pending_requests = self.db.query(ApprovalRequest).filter(
            ApprovalRequest.workflow_id == workflow_id,
            ApprovalRequest.status == ApprovalStatus.PENDING
        ).all()
        
        for request in pending_requests:
            request.status = ApprovalStatus.CANCELLED
            request.updated_at = datetime.utcnow()
        
        self.db.commit()
        
        # Emit rollback event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.WORKFLOW_ROLLBACK,
            workflow_id=workflow_id,
            data={"reason": reason, "previous_status": workflow.status.value}
        ))
        
        return workflow
    
    async def check_timeouts(self):
        """Check for timed out workflows and approval requests."""
        now = datetime.utcnow()
        
        # Check workflow timeouts
        timed_out_workflows = self.db.query(Workflow).filter(
            Workflow.timeout_at <= now,
            Workflow.status.in_([WorkflowStatus.RUNNING, WorkflowStatus.WAITING_FOR_APPROVAL])
        ).all()
        
        for workflow in timed_out_workflows:
            workflow.status = WorkflowStatus.TIMEOUT
            workflow.updated_at = now
            self.db.commit()
            
            # Emit timeout event
            await event_bus.publish(Event(
                id=str(uuid4()),
                type=EventType.APPROVAL_TIMEOUT,
                workflow_id=workflow.id,
                data={"timeout_at": workflow.timeout_at.isoformat()}
            ))
        
        # Check approval request timeouts
        timed_out_requests = self.db.query(ApprovalRequest).filter(
            ApprovalRequest.timeout_at <= now,
            ApprovalRequest.status == ApprovalStatus.PENDING
        ).all()
        
        for request in timed_out_requests:
            request.status = ApprovalStatus.TIMEOUT
            request.updated_at = now
            
            # Update workflow status
            workflow = self.db.query(Workflow).filter(
                Workflow.id == request.workflow_id
            ).first()
            if workflow:
                workflow.status = WorkflowStatus.TIMEOUT
                workflow.updated_at = now
            
            self.db.commit()
            
            # Emit timeout event
            await event_bus.publish(Event(
                id=str(uuid4()),
                type=EventType.APPROVAL_TIMEOUT,
                workflow_id=request.workflow_id,
                approval_request_id=request.id,
                data={"timeout_at": request.timeout_at.isoformat()}
            ))
    
    def get_workflow_state(self, workflow_id: UUID) -> Optional[Dict[str, Any]]:
        """Get the current state of a workflow."""
        workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not workflow:
            return None
        
        # Get pending approval requests
        pending_requests = self.db.query(ApprovalRequest).filter(
            ApprovalRequest.workflow_id == workflow_id,
            ApprovalRequest.status == ApprovalStatus.PENDING
        ).all()
        
        # Get recent events
        recent_events = self.db.query(EventLog).filter(
            EventLog.workflow_id == workflow_id
        ).order_by(EventLog.created_at.desc()).limit(10).all()
        
        return {
            "workflow": {
                "id": str(workflow.id),
                "name": workflow.name,
                "status": workflow.status.value,
                "context": workflow.context,
                "created_at": workflow.created_at.isoformat(),
                "updated_at": workflow.updated_at.isoformat(),
                "timeout_at": workflow.timeout_at.isoformat() if workflow.timeout_at else None
            },
            "pending_approvals": [
                {
                    "id": str(req.id),
                    "title": req.title,
                    "description": req.description,
                    "channel": req.channel.value,
                    "created_at": req.created_at.isoformat()
                }
                for req in pending_requests
            ],
            "recent_events": [
                {
                    "type": event.event_type.value,
                    "data": event.event_data,
                    "created_at": event.created_at.isoformat()
                }
                for event in recent_events
            ]
        }
