"""Workflow templates and patterns for the orchestration platform."""

import json
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from models import (
    WorkflowTemplate, WorkflowNode, WorkflowEdge, Workflow,
    NodeType, WorkflowStatus, WorkflowCreate
)
from state_manager import StateManager


class WorkflowTemplateManager:
    """Manager for workflow templates and patterns."""
    
    def __init__(self, db: Session):
        self.db = db
        self.state_manager = StateManager(db)
        self._initialize_default_templates()
    
    def _initialize_default_templates(self):
        """Initialize default workflow templates."""
        default_templates = [
            self._create_approval_workflow_template(),
            self._create_data_processing_template(),
            self._create_conditional_workflow_template(),
            self._create_parallel_processing_template(),
            self._create_loop_workflow_template(),
            self._create_agent_handoff_template(),
            self._create_webhook_integration_template()
        ]
        
        for template_data in default_templates:
            # Check if template already exists
            existing = self.db.query(WorkflowTemplate).filter(
                WorkflowTemplate.name == template_data["name"]
            ).first()
            
            if not existing:
                template = WorkflowTemplate(
                    name=template_data["name"],
                    description=template_data["description"],
                    category=template_data["category"],
                    template_data=template_data["template_data"],
                    is_public=True,
                    created_by="system"
                )
                self.db.add(template)
        
        self.db.commit()
    
    def _create_approval_workflow_template(self) -> Dict[str, Any]:
        """Create approval workflow template."""
        return {
            "name": "Simple Approval Workflow",
            "description": "A basic workflow with human approval step",
            "category": "approval",
            "template_data": {
                "nodes": [
                    {
                        "id": "start",
                        "type": "start",
                        "name": "Start",
                        "position": {"x": 100, "y": 100},
                        "configuration": {}
                    },
                    {
                        "id": "approval",
                        "type": "human_approval",
                        "name": "Human Approval",
                        "position": {"x": 300, "y": 100},
                        "configuration": {
                            "title": "Approval Required",
                            "description": "Please review and approve this request",
                            "ui_schema": {
                                "type": "form",
                                "fields": [
                                    {
                                        "name": "decision",
                                        "type": "radio",
                                        "label": "Decision",
                                        "options": [
                                            {"value": "approve", "label": "Approve"},
                                            {"value": "reject", "label": "Reject"}
                                        ]
                                    },
                                    {
                                        "name": "comments",
                                        "type": "textarea",
                                        "label": "Comments"
                                    }
                                ]
                            }
                        }
                    },
                    {
                        "id": "end",
                        "type": "end",
                        "name": "End",
                        "position": {"x": 500, "y": 100},
                        "configuration": {}
                    }
                ],
                "edges": [
                    {
                        "source": "start",
                        "target": "approval"
                    },
                    {
                        "source": "approval",
                        "target": "end"
                    }
                ]
            }
        }
    
    def _create_data_processing_template(self) -> Dict[str, Any]:
        """Create data processing workflow template."""
        return {
            "name": "Data Processing Pipeline",
            "description": "Process data through multiple transformation steps",
            "category": "data_processing",
            "template_data": {
                "nodes": [
                    {
                        "id": "start",
                        "type": "start",
                        "name": "Start",
                        "position": {"x": 100, "y": 100},
                        "configuration": {}
                    },
                    {
                        "id": "load_data",
                        "type": "agent",
                        "name": "Load Data",
                        "position": {"x": 300, "y": 100},
                        "configuration": {
                            "agent_name": "data_loader",
                            "description": "Load data from source"
                        }
                    },
                    {
                        "id": "transform_data",
                        "type": "agent",
                        "name": "Transform Data",
                        "position": {"x": 500, "y": 100},
                        "configuration": {
                            "agent_name": "data_transformer",
                            "description": "Transform and clean data"
                        }
                    },
                    {
                        "id": "validate_data",
                        "type": "agent",
                        "name": "Validate Data",
                        "position": {"x": 700, "y": 100},
                        "configuration": {
                            "agent_name": "data_validator",
                            "description": "Validate data quality"
                        }
                    },
                    {
                        "id": "end",
                        "type": "end",
                        "name": "End",
                        "position": {"x": 900, "y": 100},
                        "configuration": {}
                    }
                ],
                "edges": [
                    {"source": "start", "target": "load_data"},
                    {"source": "load_data", "target": "transform_data"},
                    {"source": "transform_data", "target": "validate_data"},
                    {"source": "validate_data", "target": "end"}
                ]
            }
        }
    
    def _create_conditional_workflow_template(self) -> Dict[str, Any]:
        """Create conditional workflow template."""
        return {
            "name": "Conditional Processing",
            "description": "Workflow with conditional branching based on data",
            "category": "conditional",
            "template_data": {
                "nodes": [
                    {
                        "id": "start",
                        "type": "start",
                        "name": "Start",
                        "position": {"x": 100, "y": 200},
                        "configuration": {}
                    },
                    {
                        "id": "check_condition",
                        "type": "condition",
                        "name": "Check Condition",
                        "position": {"x": 300, "y": 200},
                        "configuration": {
                            "condition": "${amount} > 1000"
                        }
                    },
                    {
                        "id": "high_value_process",
                        "type": "agent",
                        "name": "High Value Process",
                        "position": {"x": 500, "y": 100},
                        "configuration": {
                            "agent_name": "high_value_processor",
                            "description": "Process high value items"
                        }
                    },
                    {
                        "id": "low_value_process",
                        "type": "agent",
                        "name": "Low Value Process",
                        "position": {"x": 500, "y": 300},
                        "configuration": {
                            "agent_name": "low_value_processor",
                            "description": "Process low value items"
                        }
                    },
                    {
                        "id": "merge",
                        "type": "merge",
                        "name": "Merge Results",
                        "position": {"x": 700, "y": 200},
                        "configuration": {
                            "strategy": "combine"
                        }
                    },
                    {
                        "id": "end",
                        "type": "end",
                        "name": "End",
                        "position": {"x": 900, "y": 200},
                        "configuration": {}
                    }
                ],
                "edges": [
                    {"source": "start", "target": "check_condition"},
                    {
                        "source": "check_condition",
                        "target": "high_value_process",
                        "condition": {"type": "true"}
                    },
                    {
                        "source": "check_condition",
                        "target": "low_value_process",
                        "condition": {"type": "false"}
                    },
                    {"source": "high_value_process", "target": "merge"},
                    {"source": "low_value_process", "target": "merge"},
                    {"source": "merge", "target": "end"}
                ]
            }
        }
    
    def _create_parallel_processing_template(self) -> Dict[str, Any]:
        """Create parallel processing workflow template."""
        return {
            "name": "Parallel Processing",
            "description": "Process multiple tasks in parallel",
            "category": "parallel",
            "template_data": {
                "nodes": [
                    {
                        "id": "start",
                        "type": "start",
                        "name": "Start",
                        "position": {"x": 100, "y": 200},
                        "configuration": {}
                    },
                    {
                        "id": "split",
                        "type": "parallel",
                        "name": "Split Tasks",
                        "position": {"x": 300, "y": 200},
                        "configuration": {
                            "branches": [
                                {"name": "task1", "description": "First parallel task"},
                                {"name": "task2", "description": "Second parallel task"},
                                {"name": "task3", "description": "Third parallel task"}
                            ]
                        }
                    },
                    {
                        "id": "task1",
                        "type": "agent",
                        "name": "Task 1",
                        "position": {"x": 500, "y": 100},
                        "configuration": {
                            "agent_name": "task1_agent"
                        }
                    },
                    {
                        "id": "task2",
                        "type": "agent",
                        "name": "Task 2",
                        "position": {"x": 500, "y": 200},
                        "configuration": {
                            "agent_name": "task2_agent"
                        }
                    },
                    {
                        "id": "task3",
                        "type": "agent",
                        "name": "Task 3",
                        "position": {"x": 500, "y": 300},
                        "configuration": {
                            "agent_name": "task3_agent"
                        }
                    },
                    {
                        "id": "merge",
                        "type": "merge",
                        "name": "Merge Results",
                        "position": {"x": 700, "y": 200},
                        "configuration": {
                            "strategy": "combine"
                        }
                    },
                    {
                        "id": "end",
                        "type": "end",
                        "name": "End",
                        "position": {"x": 900, "y": 200},
                        "configuration": {}
                    }
                ],
                "edges": [
                    {"source": "start", "target": "split"},
                    {"source": "split", "target": "task1"},
                    {"source": "split", "target": "task2"},
                    {"source": "split", "target": "task3"},
                    {"source": "task1", "target": "merge"},
                    {"source": "task2", "target": "merge"},
                    {"source": "task3", "target": "merge"},
                    {"source": "merge", "target": "end"}
                ]
            }
        }
    
    def _create_loop_workflow_template(self) -> Dict[str, Any]:
        """Create loop workflow template."""
        return {
            "name": "Iterative Processing",
            "description": "Process items in a loop until condition is met",
            "category": "loop",
            "template_data": {
                "nodes": [
                    {
                        "id": "start",
                        "type": "start",
                        "name": "Start",
                        "position": {"x": 100, "y": 200},
                        "configuration": {}
                    },
                    {
                        "id": "initialize",
                        "type": "agent",
                        "name": "Initialize",
                        "position": {"x": 300, "y": 200},
                        "configuration": {
                            "agent_name": "initializer",
                            "description": "Initialize loop variables"
                        }
                    },
                    {
                        "id": "loop",
                        "type": "loop",
                        "name": "Process Loop",
                        "position": {"x": 500, "y": 200},
                        "configuration": {
                            "max_iterations": 10,
                            "condition": "${iteration_count} < ${max_items}"
                        }
                    },
                    {
                        "id": "process_item",
                        "type": "agent",
                        "name": "Process Item",
                        "position": {"x": 700, "y": 200},
                        "configuration": {
                            "agent_name": "item_processor",
                            "description": "Process current item"
                        }
                    },
                    {
                        "id": "end",
                        "type": "end",
                        "name": "End",
                        "position": {"x": 900, "y": 200},
                        "configuration": {}
                    }
                ],
                "edges": [
                    {"source": "start", "target": "initialize"},
                    {"source": "initialize", "target": "loop"},
                    {"source": "loop", "target": "process_item"},
                    {"source": "process_item", "target": "loop"},
                    {"source": "loop", "target": "end"}
                ]
            }
        }
    
    def _create_agent_handoff_template(self) -> Dict[str, Any]:
        """Create agent handoff workflow template."""
        return {
            "name": "Multi-Agent Collaboration",
            "description": "Workflow with multiple agents working together",
            "category": "agent_handoff",
            "template_data": {
                "nodes": [
                    {
                        "id": "start",
                        "type": "start",
                        "name": "Start",
                        "position": {"x": 100, "y": 200},
                        "configuration": {}
                    },
                    {
                        "id": "analyzer",
                        "type": "agent",
                        "name": "Data Analyzer",
                        "position": {"x": 300, "y": 100},
                        "configuration": {
                            "agent_name": "data_analyzer",
                            "description": "Analyze input data"
                        }
                    },
                    {
                        "id": "classifier",
                        "type": "agent",
                        "name": "Data Classifier",
                        "position": {"x": 500, "y": 100},
                        "configuration": {
                            "agent_name": "data_classifier",
                            "description": "Classify analyzed data"
                        }
                    },
                    {
                        "id": "recommender",
                        "type": "agent",
                        "name": "Recommendation Engine",
                        "position": {"x": 700, "y": 100},
                        "configuration": {
                            "agent_name": "recommendation_engine",
                            "description": "Generate recommendations"
                        }
                    },
                    {
                        "id": "human_review",
                        "type": "human_approval",
                        "name": "Human Review",
                        "position": {"x": 900, "y": 100},
                        "configuration": {
                            "title": "Review Recommendations",
                            "description": "Please review the generated recommendations"
                        }
                    },
                    {
                        "id": "executor",
                        "type": "agent",
                        "name": "Action Executor",
                        "position": {"x": 1100, "y": 100},
                        "configuration": {
                            "agent_name": "action_executor",
                            "description": "Execute approved actions"
                        }
                    },
                    {
                        "id": "end",
                        "type": "end",
                        "name": "End",
                        "position": {"x": 1300, "y": 200},
                        "configuration": {}
                    }
                ],
                "edges": [
                    {"source": "start", "target": "analyzer"},
                    {"source": "analyzer", "target": "classifier"},
                    {"source": "classifier", "target": "recommender"},
                    {"source": "recommender", "target": "human_review"},
                    {"source": "human_review", "target": "executor"},
                    {"source": "executor", "target": "end"}
                ]
            }
        }
    
    def _create_webhook_integration_template(self) -> Dict[str, Any]:
        """Create webhook integration workflow template."""
        return {
            "name": "Webhook Integration",
            "description": "Workflow triggered by webhook with external API calls",
            "category": "integration",
            "template_data": {
                "nodes": [
                    {
                        "id": "start",
                        "type": "start",
                        "name": "Webhook Trigger",
                        "position": {"x": 100, "y": 200},
                        "configuration": {}
                    },
                    {
                        "id": "validate_webhook",
                        "type": "agent",
                        "name": "Validate Webhook",
                        "position": {"x": 300, "y": 200},
                        "configuration": {
                            "agent_name": "webhook_validator",
                            "description": "Validate webhook payload"
                        }
                    },
                    {
                        "id": "call_external_api",
                        "type": "webhook",
                        "name": "Call External API",
                        "position": {"x": 500, "y": 200},
                        "configuration": {
                            "url": "https://api.example.com/process",
                            "method": "POST",
                            "headers": {
                                "Content-Type": "application/json",
                                "Authorization": "Bearer ${api_token}"
                            }
                        }
                    },
                    {
                        "id": "process_response",
                        "type": "agent",
                        "name": "Process Response",
                        "position": {"x": 700, "y": 200},
                        "configuration": {
                            "agent_name": "response_processor",
                            "description": "Process API response"
                        }
                    },
                    {
                        "id": "send_notification",
                        "type": "webhook",
                        "name": "Send Notification",
                        "position": {"x": 900, "y": 200},
                        "configuration": {
                            "url": "https://hooks.slack.com/services/...",
                            "method": "POST",
                            "headers": {
                                "Content-Type": "application/json"
                            }
                        }
                    },
                    {
                        "id": "end",
                        "type": "end",
                        "name": "End",
                        "position": {"x": 1100, "y": 200},
                        "configuration": {}
                    }
                ],
                "edges": [
                    {"source": "start", "target": "validate_webhook"},
                    {"source": "validate_webhook", "target": "call_external_api"},
                    {"source": "call_external_api", "target": "process_response"},
                    {"source": "process_response", "target": "send_notification"},
                    {"source": "send_notification", "target": "end"}
                ]
            }
        }
    
    async def create_template(
        self,
        name: str,
        description: str,
        category: str,
        template_data: Dict[str, Any],
        is_public: bool = False,
        created_by: Optional[str] = None
    ) -> WorkflowTemplate:
        """Create a new workflow template."""
        template = WorkflowTemplate(
            name=name,
            description=description,
            category=category,
            template_data=template_data,
            is_public=is_public,
            created_by=created_by
        )
        
        self.db.add(template)
        self.db.commit()
        self.db.refresh(template)
        
        return template
    
    async def get_template(self, template_id: UUID) -> Optional[WorkflowTemplate]:
        """Get a workflow template by ID."""
        return self.db.query(WorkflowTemplate).filter(WorkflowTemplate.id == template_id).first()
    
    async def list_templates(
        self,
        category: Optional[str] = None,
        is_public: Optional[bool] = None
    ) -> List[WorkflowTemplate]:
        """List workflow templates."""
        query = self.db.query(WorkflowTemplate)
        
        if category:
            query = query.filter(WorkflowTemplate.category == category)
        
        if is_public is not None:
            query = query.filter(WorkflowTemplate.is_public == is_public)
        
        return query.order_by(WorkflowTemplate.created_at.desc()).all()
    
    async def create_workflow_from_template(
        self,
        template_id: UUID,
        workflow_name: str,
        workflow_description: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
        timeout_minutes: Optional[int] = None
    ) -> Workflow:
        """Create a workflow from a template."""
        template = await self.get_template(template_id)
        if not template:
            raise ValueError(f"Template {template_id} not found")
        
        # Create workflow
        workflow_data = WorkflowCreate(
            name=workflow_name,
            description=workflow_description or template.description,
            context=context or {},
            timeout_minutes=timeout_minutes
        )
        
        workflow = await self.state_manager.create_workflow(
            name=workflow_data.name,
            description=workflow_data.description,
            context=workflow_data.context,
            timeout_minutes=workflow_data.timeout_minutes
        )
        
        # Create nodes from template
        template_nodes = template.template_data.get("nodes", [])
        node_id_mapping = {}
        
        for template_node in template_nodes:
            node = WorkflowNode(
                workflow_id=workflow.id,
                node_type=NodeType(template_node["type"]),
                name=template_node["name"],
                description=template_node.get("description"),
                position_x=template_node.get("position", {}).get("x", 0),
                position_y=template_node.get("position", {}).get("y", 0),
                configuration=template_node.get("configuration", {})
            )
            
            self.db.add(node)
            self.db.flush()  # Get the ID
            
            # Map template node ID to actual node ID
            node_id_mapping[template_node["id"]] = node.id
        
        # Create edges from template
        template_edges = template.template_data.get("edges", [])
        
        for template_edge in template_edges:
            source_id = node_id_mapping.get(template_edge["source"])
            target_id = node_id_mapping.get(template_edge["target"])
            
            if source_id and target_id:
                edge = WorkflowEdge(
                    workflow_id=workflow.id,
                    source_node_id=source_id,
                    target_node_id=target_id,
                    condition=template_edge.get("condition")
                )
                self.db.add(edge)
        
        self.db.commit()
        return workflow
    
    async def update_template(
        self,
        template_id: UUID,
        name: Optional[str] = None,
        description: Optional[str] = None,
        category: Optional[str] = None,
        template_data: Optional[Dict[str, Any]] = None,
        is_public: Optional[bool] = None
    ) -> Optional[WorkflowTemplate]:
        """Update a workflow template."""
        template = await self.get_template(template_id)
        if not template:
            return None
        
        if name is not None:
            template.name = name
        if description is not None:
            template.description = description
        if category is not None:
            template.category = category
        if template_data is not None:
            template.template_data = template_data
        if is_public is not None:
            template.is_public = is_public
        
        template.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(template)
        
        return template
    
    async def delete_template(self, template_id: UUID) -> bool:
        """Delete a workflow template."""
        template = await self.get_template(template_id)
        if not template:
            return False
        
        self.db.delete(template)
        self.db.commit()
        return True
    
    async def get_template_categories(self) -> List[str]:
        """Get all template categories."""
        categories = self.db.query(WorkflowTemplate.category).distinct().all()
        return [cat[0] for cat in categories if cat[0]]


# Global workflow template manager instance
workflow_template_manager = None

def get_workflow_template_manager(db: Session) -> WorkflowTemplateManager:
    """Get the global workflow template manager instance."""
    global workflow_template_manager
    if workflow_template_manager is None:
        workflow_template_manager = WorkflowTemplateManager(db)
    return workflow_template_manager
