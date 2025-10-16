"""Data models for the Human-in-the-Loop system."""

from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional, Union
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy import Column, DateTime, Enum as SQLEnum, JSON, String, Text, Boolean, Integer
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import Session

Base = declarative_base()


class WorkflowStatus(str, Enum):
    """Workflow execution status."""
    PENDING = "pending"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    TIMEOUT = "timeout"
    FAILED = "failed"
    COMPLETED = "completed"
    ROLLED_BACK = "rolled_back"


class ApprovalStatus(str, Enum):
    """Approval request status."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


class ChannelType(str, Enum):
    """Communication channel types."""
    WEB = "web"
    SLACK = "slack"
    EMAIL = "email"
    API = "api"


class EventType(str, Enum):
    """Event types in the system."""
    WORKFLOW_STARTED = "workflow_started"
    WORKFLOW_COMPLETED = "workflow_completed"
    APPROVAL_REQUESTED = "approval_requested"
    APPROVAL_RECEIVED = "approval_received"
    APPROVAL_TIMEOUT = "approval_timeout"
    WORKFLOW_ROLLBACK = "workflow_rollback"
    ERROR_OCCURRED = "error_occurred"
    # Orchestration events
    NODE_STARTED = "node_started"
    NODE_COMPLETED = "node_completed"
    NODE_FAILED = "node_failed"
    AGENT_HANDOFF = "agent_handoff"
    WORKFLOW_PAUSED = "workflow_paused"
    WORKFLOW_RESUMED = "workflow_resumed"
    LOOP_ITERATION = "loop_iteration"
    BRANCH_CONDITION = "branch_condition"


class NodeType(str, Enum):
    """Types of workflow nodes."""
    START = "start"
    END = "end"
    AGENT = "agent"
    HUMAN_APPROVAL = "human_approval"
    CONDITION = "condition"
    LOOP = "loop"
    PARALLEL = "parallel"
    MERGE = "merge"
    DELAY = "delay"
    WEBHOOK = "webhook"
    CUSTOM = "custom"


class NodeStatus(str, Enum):
    """Node execution status."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    WAITING = "waiting"


class AgentType(str, Enum):
    """Types of agents that can be registered."""
    LLM_AGENT = "llm_agent"
    TOOL_AGENT = "tool_agent"
    API_AGENT = "api_agent"
    CUSTOM_AGENT = "custom_agent"


# SQLAlchemy Models
class Workflow(Base):
    """Workflow database model."""
    __tablename__ = "workflows"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name = Column(String(255), nullable=False)
    description = Column(Text)
    status = Column(SQLEnum(WorkflowStatus), default=WorkflowStatus.PENDING)
    context = Column(JSON)  # Workflow-specific data
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = Column(DateTime)
    timeout_at = Column(DateTime)


class ApprovalRequest(Base):
    """Approval request database model."""
    __tablename__ = "approval_requests"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    workflow_id = Column(String(36), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text)
    status = Column(SQLEnum(ApprovalStatus), default=ApprovalStatus.PENDING)
    ui_schema = Column(JSON)  # Dynamic UI configuration
    context = Column(JSON)  # Request-specific data
    channel = Column(SQLEnum(ChannelType), default=ChannelType.WEB)
    channel_id = Column(String(255))  # Slack channel, email address, etc.
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    timeout_at = Column(DateTime)
    approved_at = Column(DateTime)
    approved_by = Column(String(255))


class ApprovalResponse(Base):
    """Approval response database model."""
    __tablename__ = "approval_responses"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    approval_request_id = Column(String(36), nullable=False)
    status = Column(SQLEnum(ApprovalStatus), nullable=False)
    feedback = Column(Text)
    response_data = Column(JSON)  # Additional response data
    responded_by = Column(String(255))
    responded_at = Column(DateTime, default=datetime.utcnow)
    channel = Column(SQLEnum(ChannelType))


class EventLog(Base):
    """Event log database model."""
    __tablename__ = "event_logs"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    workflow_id = Column(String(36))
    approval_request_id = Column(String(36))
    node_id = Column(String(36))  # For orchestration events
    event_type = Column(SQLEnum(EventType), nullable=False)
    event_data = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow)


class WorkflowTemplate(Base):
    """Workflow template database model."""
    __tablename__ = "workflow_templates"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name = Column(String(255), nullable=False)
    description = Column(Text)
    category = Column(String(100))
    template_data = Column(JSON)  # Workflow definition
    is_public = Column(Boolean, default=False)
    created_by = Column(String(255))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class WorkflowNode(Base):
    """Workflow node database model."""
    __tablename__ = "workflow_nodes"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    workflow_id = Column(String(36), nullable=False)
    node_type = Column(SQLEnum(NodeType), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    position_x = Column(Integer, default=0)
    position_y = Column(Integer, default=0)
    configuration = Column(JSON)  # Node-specific configuration
    status = Column(SQLEnum(NodeStatus), default=NodeStatus.PENDING)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    error_message = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class WorkflowEdge(Base):
    """Workflow edge (connection) database model."""
    __tablename__ = "workflow_edges"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    workflow_id = Column(String(36), nullable=False)
    source_node_id = Column(String(36), nullable=False)
    target_node_id = Column(String(36), nullable=False)
    condition = Column(JSON)  # Conditional logic for the edge
    created_at = Column(DateTime, default=datetime.utcnow)


class AgentRegistry(Base):
    """Agent registry database model."""
    __tablename__ = "agent_registry"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name = Column(String(255), nullable=False, unique=True)
    agent_type = Column(SQLEnum(AgentType), nullable=False)
    description = Column(Text)
    configuration = Column(JSON)  # Agent-specific configuration
    capabilities = Column(JSON)  # What the agent can do
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class NodeExecution(Base):
    """Node execution tracking database model."""
    __tablename__ = "node_executions"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    workflow_id = Column(String(36), nullable=False)
    node_id = Column(String(36), nullable=False)
    execution_id = Column(String(36), nullable=False)  # For tracking multiple executions
    status = Column(SQLEnum(NodeStatus), nullable=False)
    input_data = Column(JSON)
    output_data = Column(JSON)
    error_data = Column(JSON)
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime)
    duration_ms = Column(Integer)


# Pydantic Models for API
class WorkflowCreate(BaseModel):
    """Request model for creating a workflow."""
    name: str
    description: Optional[str] = None
    context: Optional[Dict[str, Any]] = None
    timeout_minutes: Optional[int] = None


class WorkflowResponse(BaseModel):
    """Response model for workflow data."""
    id: UUID
    name: str
    description: Optional[str]
    status: WorkflowStatus
    context: Optional[Dict[str, Any]]
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime]
    timeout_at: Optional[datetime]
    
    class Config:
        from_attributes = True


class ApprovalRequestCreate(BaseModel):
    """Request model for creating an approval request."""
    workflow_id: UUID
    title: str
    description: Optional[str] = None
    ui_schema: Optional[Dict[str, Any]] = None
    context: Optional[Dict[str, Any]] = None
    channel: ChannelType = ChannelType.WEB
    channel_id: Optional[str] = None
    timeout_minutes: Optional[int] = None


class ApprovalRequestResponse(BaseModel):
    """Response model for approval request data."""
    id: UUID
    workflow_id: UUID
    title: str
    description: Optional[str]
    status: ApprovalStatus
    ui_schema: Optional[Dict[str, Any]]
    context: Optional[Dict[str, Any]]
    channel: ChannelType
    channel_id: Optional[str]
    created_at: datetime
    updated_at: datetime
    timeout_at: Optional[datetime]
    approved_at: Optional[datetime]
    approved_by: Optional[str]
    
    class Config:
        from_attributes = True


class ApprovalResponseCreate(BaseModel):
    """Request model for approval response."""
    approval_request_id: UUID
    status: ApprovalStatus
    feedback: Optional[str] = None
    response_data: Optional[Dict[str, Any]] = None
    responded_by: Optional[str] = None


class ApprovalResponseResponse(BaseModel):
    """Response model for approval response data."""
    id: UUID
    approval_request_id: UUID
    status: ApprovalStatus
    feedback: Optional[str]
    response_data: Optional[Dict[str, Any]]
    responded_by: Optional[str]
    responded_at: datetime
    channel: ChannelType
    
    class Config:
        from_attributes = True


class EventLogResponse(BaseModel):
    """Response model for event log data."""
    id: UUID
    workflow_id: Optional[UUID]
    approval_request_id: Optional[UUID]
    node_id: Optional[UUID]
    event_type: EventType
    event_data: Optional[Dict[str, Any]]
    created_at: datetime
    
    class Config:
        from_attributes = True


# Orchestration Pydantic Models
class WorkflowTemplateCreate(BaseModel):
    """Request model for creating a workflow template."""
    name: str
    description: Optional[str] = None
    category: Optional[str] = None
    template_data: Dict[str, Any]
    is_public: bool = False


class WorkflowTemplateResponse(BaseModel):
    """Response model for workflow template data."""
    id: UUID
    name: str
    description: Optional[str]
    category: Optional[str]
    template_data: Dict[str, Any]
    is_public: bool
    created_by: Optional[str]
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class WorkflowNodeCreate(BaseModel):
    """Request model for creating a workflow node."""
    workflow_id: UUID
    node_type: NodeType
    name: str
    description: Optional[str] = None
    position_x: int = 0
    position_y: int = 0
    configuration: Optional[Dict[str, Any]] = None


class WorkflowNodeResponse(BaseModel):
    """Response model for workflow node data."""
    id: UUID
    workflow_id: UUID
    node_type: NodeType
    name: str
    description: Optional[str]
    position_x: int
    position_y: int
    configuration: Optional[Dict[str, Any]]
    status: NodeStatus
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    error_message: Optional[str]
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class WorkflowEdgeCreate(BaseModel):
    """Request model for creating a workflow edge."""
    workflow_id: UUID
    source_node_id: UUID
    target_node_id: UUID
    condition: Optional[Dict[str, Any]] = None


class WorkflowEdgeResponse(BaseModel):
    """Response model for workflow edge data."""
    id: UUID
    workflow_id: UUID
    source_node_id: UUID
    target_node_id: UUID
    condition: Optional[Dict[str, Any]]
    created_at: datetime
    
    class Config:
        from_attributes = True


class AgentRegistryCreate(BaseModel):
    """Request model for registering an agent."""
    name: str
    agent_type: AgentType
    description: Optional[str] = None
    configuration: Optional[Dict[str, Any]] = None
    capabilities: Optional[Dict[str, Any]] = None


class AgentRegistryResponse(BaseModel):
    """Response model for agent registry data."""
    id: UUID
    name: str
    agent_type: AgentType
    description: Optional[str]
    configuration: Optional[Dict[str, Any]]
    capabilities: Optional[Dict[str, Any]]
    is_active: bool
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class WorkflowDefinition(BaseModel):
    """Complete workflow definition for orchestration."""
    name: str
    description: Optional[str] = None
    nodes: List[WorkflowNodeCreate]
    edges: List[WorkflowEdgeCreate]
    context: Optional[Dict[str, Any]] = None
    timeout_minutes: Optional[int] = None


class NodeExecutionResponse(BaseModel):
    """Response model for node execution data."""
    id: UUID
    workflow_id: UUID
    node_id: UUID
    execution_id: UUID
    status: NodeStatus
    input_data: Optional[Dict[str, Any]]
    output_data: Optional[Dict[str, Any]]
    error_data: Optional[Dict[str, Any]]
    started_at: datetime
    completed_at: Optional[datetime]
    duration_ms: Optional[int]
    
    class Config:
        from_attributes = True
