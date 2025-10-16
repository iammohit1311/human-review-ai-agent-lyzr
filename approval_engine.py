"""Approval engine for handling approval logic and UI generation."""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from uuid import UUID

from jinja2 import Template
from sqlalchemy.orm import Session

from models import ApprovalRequest, ApprovalStatus, ChannelType, WorkflowStatus
from state_manager import StateManager


class ApprovalEngine:
    """Engine for managing approval processes."""
    
    def __init__(self, db: Session):
        self.db = db
        self.state_manager = StateManager(db)
    
    def generate_approval_ui(self, approval_request: ApprovalRequest) -> Dict[str, Any]:
        """Generate dynamic UI configuration for approval request."""
        ui_schema = approval_request.ui_schema or {}
        
        # Default UI schema if none provided
        if not ui_schema:
            ui_schema = {
                "type": "form",
                "title": approval_request.title,
                "description": approval_request.description,
                "fields": [
                    {
                        "name": "decision",
                        "type": "radio",
                        "label": "Decision",
                        "required": True,
                        "options": [
                            {"value": "approve", "label": "Approve"},
                            {"value": "reject", "label": "Reject"}
                        ]
                    },
                    {
                        "name": "feedback",
                        "type": "textarea",
                        "label": "Feedback (optional)",
                        "required": False,
                        "placeholder": "Add any comments or feedback..."
                    }
                ],
                "actions": [
                    {
                        "type": "submit",
                        "label": "Submit Decision",
                        "style": "primary"
                    }
                ]
            }
        
        # Add metadata
        ui_schema["metadata"] = {
            "approval_request_id": str(approval_request.id),
            "workflow_id": str(approval_request.workflow_id),
            "created_at": approval_request.created_at.isoformat(),
            "timeout_at": approval_request.timeout_at.isoformat() if approval_request.timeout_at else None,
            "channel": approval_request.channel.value
        }
        
        return ui_schema
    
    def generate_slack_message(self, approval_request: ApprovalRequest) -> Dict[str, Any]:
        """Generate Slack message for approval request."""
        ui_schema = self.generate_approval_ui(approval_request)
        
        # Create interactive Slack blocks
        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"🔔 {approval_request.title}"
                }
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": approval_request.description or "Approval required for workflow step."
                }
            }
        ]
        
        # Add context information if available
        if approval_request.context:
            context_text = "\n".join([f"• {k}: {v}" for k, v in approval_request.context.items()])
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Context:*\n{context_text}"
                }
            })
        
        # Add approval buttons
        blocks.append({
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "✅ Approve"
                    },
                    "style": "primary",
                    "action_id": "approve",
                    "value": str(approval_request.id)
                },
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "❌ Reject"
                    },
                    "style": "danger",
                    "action_id": "reject",
                    "value": str(approval_request.id)
                }
            ]
        })
        
        # Add timeout information
        if approval_request.timeout_at:
            timeout_text = f"⏰ Timeout: {approval_request.timeout_at.strftime('%Y-%m-%d %H:%M:%S UTC')}"
            blocks.append({
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": timeout_text
                    }
                ]
            })
        
        return {
            "blocks": blocks,
            "text": f"Approval required: {approval_request.title}",
            "metadata": {
                "approval_request_id": str(approval_request.id),
                "workflow_id": str(approval_request.workflow_id)
            }
        }
    
    def generate_email_template(self, approval_request: ApprovalRequest) -> str:
        """Generate email template for approval request."""
        template_str = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Approval Required: {{ title }}</title>
    <style>
        body { font-family: Arial, sans-serif; line-height: 1.6; color: #333; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .header { background-color: #f4f4f4; padding: 20px; border-radius: 5px; }
        .content { padding: 20px 0; }
        .button { display: inline-block; padding: 10px 20px; margin: 10px 5px; 
                 text-decoration: none; border-radius: 5px; font-weight: bold; }
        .approve { background-color: #28a745; color: white; }
        .reject { background-color: #dc3545; color: white; }
        .context { background-color: #f8f9fa; padding: 15px; border-radius: 5px; margin: 15px 0; }
        .footer { font-size: 12px; color: #666; margin-top: 30px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🔔 Approval Required</h1>
            <h2>{{ title }}</h2>
        </div>
        
        <div class="content">
            {% if description %}
            <p>{{ description }}</p>
            {% endif %}
            
            {% if context %}
            <div class="context">
                <h3>Context:</h3>
                <ul>
                {% for key, value in context.items() %}
                    <li><strong>{{ key }}:</strong> {{ value }}</li>
                {% endfor %}
                </ul>
            </div>
            {% endif %}
            
            <p>Please review and make your decision:</p>
            
            <a href="{{ approve_url }}" class="button approve">✅ Approve</a>
            <a href="{{ reject_url }}" class="button reject">❌ Reject</a>
            
            {% if timeout_at %}
            <p><strong>⏰ Timeout:</strong> {{ timeout_at }}</p>
            {% endif %}
        </div>
        
        <div class="footer">
            <p>This is an automated approval request from the Human-in-the-Loop system.</p>
            <p>Approval Request ID: {{ approval_request_id }}</p>
            <p>Workflow ID: {{ workflow_id }}</p>
        </div>
    </div>
</body>
</html>
        """
        
        template = Template(template_str)
        return template.render(
            title=approval_request.title,
            description=approval_request.description,
            context=approval_request.context,
            timeout_at=approval_request.timeout_at.strftime('%Y-%m-%d %H:%M:%S UTC') if approval_request.timeout_at else None,
            approve_url=f"/api/approvals/{approval_request.id}/respond?status=approved",
            reject_url=f"/api/approvals/{approval_request.id}/respond?status=rejected",
            approval_request_id=str(approval_request.id),
            workflow_id=str(approval_request.workflow_id)
        )
    
    async def process_approval_response(
        self,
        approval_request_id: UUID,
        response_data: Dict[str, Any],
        channel: ChannelType,
        responded_by: Optional[str] = None
    ) -> bool:
        """Process an approval response."""
        approval_request = self.db.query(ApprovalRequest).filter(
            ApprovalRequest.id == approval_request_id
        ).first()
        
        if not approval_request:
            raise ValueError(f"Approval request {approval_request_id} not found")
        
        if approval_request.status != ApprovalStatus.PENDING:
            raise ValueError(f"Approval request {approval_request_id} is not pending")
        
        # Extract decision from response data
        decision = response_data.get("decision", "").lower()
        feedback = response_data.get("feedback", "")
        
        # Determine approval status
        if decision in ["approve", "approved", "yes", "true"]:
            status = ApprovalStatus.APPROVED
        elif decision in ["reject", "rejected", "no", "false"]:
            status = ApprovalStatus.REJECTED
        else:
            raise ValueError(f"Invalid decision: {decision}")
        
        # Process the response
        success = await self.state_manager.respond_to_approval(
            approval_request_id=approval_request_id,
            status=status,
            feedback=feedback,
            response_data=response_data,
            responded_by=responded_by
        )
        
        return success
    
    def get_approval_statistics(self, workflow_id: Optional[UUID] = None) -> Dict[str, Any]:
        """Get approval statistics."""
        query = self.db.query(ApprovalRequest)
        
        if workflow_id:
            query = query.filter(ApprovalRequest.workflow_id == workflow_id)
        
        total_requests = query.count()
        
        status_counts = {}
        for status in ApprovalStatus:
            count = query.filter(ApprovalRequest.status == status).count()
            status_counts[status.value] = count
        
        # Calculate average response time
        completed_requests = query.filter(
            ApprovalRequest.status.in_([ApprovalStatus.APPROVED, ApprovalStatus.REJECTED]),
            ApprovalRequest.approved_at.isnot(None)
        ).all()
        
        if completed_requests:
            total_time = sum([
                (req.approved_at - req.created_at).total_seconds()
                for req in completed_requests
            ])
            avg_response_time = total_time / len(completed_requests)
        else:
            avg_response_time = 0
        
        return {
            "total_requests": total_requests,
            "status_counts": status_counts,
            "average_response_time_seconds": avg_response_time,
            "completion_rate": (
                (status_counts.get("approved", 0) + status_counts.get("rejected", 0)) / total_requests * 100
                if total_requests > 0 else 0
            )
        }
