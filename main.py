"""Main FastAPI application for the Human-in-the-Loop system."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from typing import List, Optional, Dict, Any
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from config import settings
from database import get_db, create_tables
from models import (
    Workflow, WorkflowCreate, WorkflowResponse, 
    ApprovalRequest, ApprovalRequestCreate, ApprovalRequestResponse,
    ApprovalResponseCreate, ApprovalResponseResponse, 
    EventLog, EventLogResponse, ChannelType,
    # Orchestration models
    WorkflowTemplate, WorkflowTemplateCreate, WorkflowTemplateResponse,
    WorkflowNode, WorkflowNodeCreate, WorkflowNodeResponse,
    WorkflowEdge, WorkflowEdgeCreate, WorkflowEdgeResponse,
    AgentRegistry, AgentRegistryCreate, AgentRegistryResponse,
    WorkflowDefinition, NodeExecutionResponse, NodeType, AgentType
)
from state_manager import StateManager
from approval_engine import ApprovalEngine
from integrations import integration_manager
from resilience import ResilienceManager
from observability import observability_manager
# Orchestration imports
from orchestration_engine import get_orchestration_engine
from agent_registry import get_agent_registry_manager
from workflow_templates import get_workflow_template_manager


# Background tasks
resilience_manager = None
event_bus_task = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    global resilience_manager, event_bus_task
    
    # Startup
    print("Starting Human-in-the-Loop system...")
    
    # Create database tables
    create_tables()
    
    # Start observability
    observability_manager.start_metrics_server()
    
    # Start resilience manager
    db = next(get_db())
    resilience_manager = ResilienceManager(db)
    resilience_task = asyncio.create_task(resilience_manager.start_background_tasks())
    
    # Start event bus
    from event_system import event_bus
    event_bus_task = asyncio.create_task(event_bus.start())
    
    print("System started successfully!")
    
    yield
    
    # Shutdown
    print("Shutting down Human-in-the-Loop system...")
    
    if resilience_manager:
        await resilience_manager.stop()
    
    if event_bus_task:
        event_bus_task.cancel()
        try:
            await event_bus_task
        except asyncio.CancelledError:
            pass
    
    print("System shutdown complete!")


# Create FastAPI app
app = FastAPI(
    title="Human-in-the-Loop System",
    description="Event-driven system for managing human approvals in agent workflows",
    version="1.0.0",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")


# Health check endpoint
@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return observability_manager.get_health_status()


# Workflow endpoints
@app.post("/api/workflows", response_model=WorkflowResponse)
async def create_workflow(
    workflow_data: WorkflowCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """Create a new workflow."""
    state_manager = StateManager(db)
    
    workflow = await state_manager.create_workflow(
        name=workflow_data.name,
        description=workflow_data.description,
        context=workflow_data.context,
        timeout_minutes=workflow_data.timeout_minutes
    )
    
    # Record metrics
    observability_manager.metrics_collector.record_workflow_created(workflow)
    observability_manager.audit_logger.log_workflow_action(
        "workflow_created", workflow.id, details={"name": workflow.name}
    )
    
    return workflow


@app.get("/api/workflows/{workflow_id}", response_model=WorkflowResponse)
async def get_workflow(workflow_id: UUID, db: Session = Depends(get_db)):
    """Get a workflow by ID."""
    workflow = db.query(Workflow).filter(Workflow.id == workflow_id).first()
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    
    return workflow


@app.post("/api/workflows/{workflow_id}/start")
async def start_workflow(workflow_id: UUID, db: Session = Depends(get_db)):
    """Start a workflow execution."""
    state_manager = StateManager(db)
    
    try:
        workflow = await state_manager.start_workflow(workflow_id)
        observability_manager.audit_logger.log_workflow_action(
            "workflow_started", workflow_id
        )
        return {"message": "Workflow started successfully", "workflow_id": str(workflow_id)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/workflows/{workflow_id}/complete")
async def complete_workflow(workflow_id: UUID, db: Session = Depends(get_db)):
    """Complete a workflow."""
    state_manager = StateManager(db)
    
    try:
        workflow = await state_manager.complete_workflow(workflow_id)
        observability_manager.metrics_collector.record_workflow_completed(workflow)
        observability_manager.audit_logger.log_workflow_action(
            "workflow_completed", workflow_id
        )
        return {"message": "Workflow completed successfully", "workflow_id": str(workflow_id)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/workflows/{workflow_id}/rollback")
async def rollback_workflow(
    workflow_id: UUID,
    reason: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Rollback a workflow."""
    state_manager = StateManager(db)
    
    try:
        workflow = await state_manager.rollback_workflow(workflow_id, reason)
        observability_manager.audit_logger.log_workflow_action(
            "workflow_rollback", workflow_id, details={"reason": reason}
        )
        return {"message": "Workflow rolled back successfully", "workflow_id": str(workflow_id)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/workflows/{workflow_id}/state")
async def get_workflow_state(workflow_id: UUID, db: Session = Depends(get_db)):
    """Get detailed workflow state."""
    state_manager = StateManager(db)
    state = state_manager.get_workflow_state(workflow_id)
    
    if not state:
        raise HTTPException(status_code=404, detail="Workflow not found")
    
    return state


# Approval endpoints
@app.post("/api/approvals", response_model=ApprovalRequestResponse)
async def create_approval_request(
    approval_data: ApprovalRequestCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """Create a new approval request."""
    state_manager = StateManager(db)
    
    try:
        approval_request = await state_manager.request_approval(
            workflow_id=approval_data.workflow_id,
            title=approval_data.title,
            description=approval_data.description,
            ui_schema=approval_data.ui_schema,
            context=approval_data.context,
            channel=approval_data.channel,
            channel_id=approval_data.channel_id,
            timeout_minutes=approval_data.timeout_minutes
        )
        
        # Record metrics
        observability_manager.metrics_collector.record_approval_requested(approval_request)
        observability_manager.audit_logger.log_approval_action(
            "approval_requested", approval_request.id, approval_data.workflow_id
        )
        
        # Send notification through integration layer
        background_tasks.add_task(
            integration_manager.send_approval_request, approval_request
        )
        
        return approval_request
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/approvals/{approval_id}", response_model=ApprovalRequestResponse)
async def get_approval_request(approval_id: UUID, db: Session = Depends(get_db)):
    """Get an approval request by ID."""
    approval_request = db.query(ApprovalRequest).filter(
        ApprovalRequest.id == approval_id
    ).first()
    
    if not approval_request:
        raise HTTPException(status_code=404, detail="Approval request not found")
    
    return approval_request


@app.post("/api/approvals/{approval_id}/respond", response_model=ApprovalResponseResponse)
async def respond_to_approval(
    approval_id: UUID,
    response_data: ApprovalResponseCreate,
    db: Session = Depends(get_db)
):
    """Respond to an approval request."""
    approval_engine = ApprovalEngine(db)
    
    try:
        success = await approval_engine.process_approval_response(
            approval_request_id=approval_id,
            response_data={
                "decision": response_data.status.value,
                "feedback": response_data.feedback,
                **(response_data.response_data or {})
            },
            channel=ChannelType.WEB,  # Default to web for API responses
            responded_by=response_data.responded_by
        )
        
        if success:
            # Get the updated approval request
            approval_request = db.query(ApprovalRequest).filter(
                ApprovalRequest.id == approval_id
            ).first()
            
            observability_manager.metrics_collector.record_approval_response(approval_request)
            observability_manager.audit_logger.log_approval_action(
                "approval_response", approval_id, approval_request.workflow_id,
                response_data.responded_by, {"status": response_data.status.value}
            )
            
            return {
                "id": str(uuid4()),
                "approval_request_id": approval_id,
                "status": response_data.status,
                "feedback": response_data.feedback,
                "response_data": response_data.response_data,
                "responded_by": response_data.responded_by,
                "responded_at": datetime.utcnow(),
                "channel": ChannelType.WEB
            }
        else:
            raise HTTPException(status_code=500, detail="Failed to process approval response")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/approvals/{approval_id}/ui")
async def get_approval_ui(approval_id: UUID, db: Session = Depends(get_db)):
    """Get dynamic UI configuration for an approval request."""
    approval_request = db.query(ApprovalRequest).filter(
        ApprovalRequest.id == approval_id
    ).first()
    
    if not approval_request:
        raise HTTPException(status_code=404, detail="Approval request not found")
    
    approval_engine = ApprovalEngine(db)
    ui_config = approval_engine.generate_approval_ui(approval_request)
    
    return ui_config


# Analytics endpoints
@app.get("/api/analytics/workflows/{workflow_id}")
async def get_workflow_analytics(workflow_id: UUID):
    """Get analytics for a specific workflow."""
    return observability_manager.get_workflow_analytics(workflow_id)


@app.get("/api/analytics/approvals")
async def get_approval_statistics(
    workflow_id: Optional[UUID] = None,
    db: Session = Depends(get_db)
):
    """Get approval statistics."""
    approval_engine = ApprovalEngine(db)
    return approval_engine.get_approval_statistics(workflow_id)


# Event endpoints
@app.get("/api/events", response_model=List[EventLogResponse])
async def get_events(
    workflow_id: Optional[UUID] = None,
    approval_request_id: Optional[UUID] = None,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    """Get event logs."""
    query = db.query(EventLog)
    
    if workflow_id:
        query = query.filter(EventLog.workflow_id == workflow_id)
    
    if approval_request_id:
        query = query.filter(EventLog.approval_request_id == approval_request_id)
    
    events = query.order_by(EventLog.created_at.desc()).limit(limit).all()
    return events


# Orchestration API endpoints

# Workflow Templates
@app.post("/api/orchestration/templates", response_model=WorkflowTemplateResponse)
async def create_workflow_template(
    template_data: WorkflowTemplateCreate,
    db: Session = Depends(get_db)
):
    """Create a new workflow template."""
    template_manager = get_workflow_template_manager(db)
    
    template = await template_manager.create_template(
        name=template_data.name,
        description=template_data.description,
        category=template_data.category,
        template_data=template_data.template_data,
        is_public=template_data.is_public,
        created_by="api_user"  # In real implementation, get from auth
    )
    
    return template


@app.get("/api/orchestration/templates", response_model=List[WorkflowTemplateResponse])
async def list_workflow_templates(
    category: Optional[str] = None,
    is_public: Optional[bool] = None,
    db: Session = Depends(get_db)
):
    """List workflow templates."""
    template_manager = get_workflow_template_manager(db)
    templates = await template_manager.list_templates(category, is_public)
    return templates


@app.get("/api/orchestration/templates/{template_id}", response_model=WorkflowTemplateResponse)
async def get_workflow_template(template_id: UUID, db: Session = Depends(get_db)):
    """Get a workflow template by ID."""
    template_manager = get_workflow_template_manager(db)
    template = await template_manager.get_template(template_id)
    
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    
    return template


@app.post("/api/orchestration/templates/{template_id}/create-workflow", response_model=WorkflowResponse)
async def create_workflow_from_template(
    template_id: UUID,
    workflow_name: str,
    workflow_description: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
    timeout_minutes: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """Create a workflow from a template."""
    template_manager = get_workflow_template_manager(db)
    
    try:
        workflow = await template_manager.create_workflow_from_template(
            template_id=template_id,
            workflow_name=workflow_name,
            workflow_description=workflow_description,
            context=context,
            timeout_minutes=timeout_minutes
        )
        return workflow
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# Workflow Nodes
@app.post("/api/orchestration/workflows/{workflow_id}/nodes", response_model=WorkflowNodeResponse)
async def create_workflow_node(
    workflow_id: UUID,
    node_data: WorkflowNodeCreate,
    db: Session = Depends(get_db)
):
    """Create a new workflow node."""
    # Verify workflow exists
    workflow = db.query(Workflow).filter(Workflow.id == workflow_id).first()
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    
    node = WorkflowNode(
        workflow_id=workflow_id,
        node_type=node_data.node_type,
        name=node_data.name,
        description=node_data.description,
        position_x=node_data.position_x,
        position_y=node_data.position_y,
        configuration=node_data.configuration or {}
    )
    
    db.add(node)
    db.commit()
    db.refresh(node)
    
    return node


@app.get("/api/orchestration/workflows/{workflow_id}/nodes", response_model=List[WorkflowNodeResponse])
async def list_workflow_nodes(workflow_id: UUID, db: Session = Depends(get_db)):
    """List nodes for a workflow."""
    nodes = db.query(WorkflowNode).filter(WorkflowNode.workflow_id == workflow_id).all()
    return nodes


@app.get("/api/orchestration/nodes/{node_id}", response_model=WorkflowNodeResponse)
async def get_workflow_node(node_id: UUID, db: Session = Depends(get_db)):
    """Get a workflow node by ID."""
    node = db.query(WorkflowNode).filter(WorkflowNode.id == node_id).first()
    
    if not node:
        raise HTTPException(status_code=404, detail="Node not found")
    
    return node


# Workflow Edges
@app.post("/api/orchestration/workflows/{workflow_id}/edges", response_model=WorkflowEdgeResponse)
async def create_workflow_edge(
    workflow_id: UUID,
    edge_data: WorkflowEdgeCreate,
    db: Session = Depends(get_db)
):
    """Create a new workflow edge."""
    # Verify workflow exists
    workflow = db.query(Workflow).filter(Workflow.id == workflow_id).first()
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    
    # Verify nodes exist
    source_node = db.query(WorkflowNode).filter(WorkflowNode.id == edge_data.source_node_id).first()
    target_node = db.query(WorkflowNode).filter(WorkflowNode.id == edge_data.target_node_id).first()
    
    if not source_node or not target_node:
        raise HTTPException(status_code=400, detail="Source or target node not found")
    
    edge = WorkflowEdge(
        workflow_id=workflow_id,
        source_node_id=edge_data.source_node_id,
        target_node_id=edge_data.target_node_id,
        condition=edge_data.condition
    )
    
    db.add(edge)
    db.commit()
    db.refresh(edge)
    
    return edge


@app.get("/api/orchestration/workflows/{workflow_id}/edges", response_model=List[WorkflowEdgeResponse])
async def list_workflow_edges(workflow_id: UUID, db: Session = Depends(get_db)):
    """List edges for a workflow."""
    edges = db.query(WorkflowEdge).filter(WorkflowEdge.workflow_id == workflow_id).all()
    return edges


# Agent Registry
@app.post("/api/orchestration/agents", response_model=AgentRegistryResponse)
async def register_agent(
    agent_data: AgentRegistryCreate,
    db: Session = Depends(get_db)
):
    """Register a new agent."""
    agent_manager = get_agent_registry_manager(db)
    
    try:
        agent = await agent_manager.register_agent(
            name=agent_data.name,
            agent_type=agent_data.agent_type,
            description=agent_data.description,
            configuration=agent_data.configuration,
            capabilities=agent_data.capabilities
        )
        return agent
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/orchestration/agents", response_model=List[AgentRegistryResponse])
async def list_agents(
    agent_type: Optional[AgentType] = None,
    db: Session = Depends(get_db)
):
    """List registered agents."""
    agent_manager = get_agent_registry_manager(db)
    agents = await agent_manager.list_agents(agent_type)
    return agents


@app.get("/api/orchestration/agents/{agent_name}")
async def get_agent(agent_name: str, db: Session = Depends(get_db)):
    """Get agent information."""
    agent_manager = get_agent_registry_manager(db)
    agent = await agent_manager.get_agent(agent_name)
    
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    return {
        "name": agent.name,
        "agent_type": agent.agent_type.value,
        "capabilities": await agent.get_capabilities(),
        "configuration": agent.configuration
    }


@app.delete("/api/orchestration/agents/{agent_name}")
async def unregister_agent(agent_name: str, db: Session = Depends(get_db)):
    """Unregister an agent."""
    agent_manager = get_agent_registry_manager(db)
    
    success = await agent_manager.unregister_agent(agent_name)
    if not success:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    return {"message": f"Agent '{agent_name}' unregistered successfully"}


# Workflow Execution
@app.post("/api/orchestration/workflows/{workflow_id}/execute")
async def execute_workflow(workflow_id: UUID, db: Session = Depends(get_db)):
    """Execute a workflow using the orchestration engine."""
    orchestration_engine = get_orchestration_engine(db)
    
    try:
        success = await orchestration_engine.execute_workflow(workflow_id)
        if success:
            return {"message": "Workflow executed successfully", "workflow_id": str(workflow_id)}
        else:
            raise HTTPException(status_code=500, detail="Workflow execution failed")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/orchestration/workflows/{workflow_id}/pause")
async def pause_workflow(workflow_id: UUID, db: Session = Depends(get_db)):
    """Pause a running workflow."""
    orchestration_engine = get_orchestration_engine(db)
    
    try:
        await orchestration_engine.pause_workflow(workflow_id)
        return {"message": "Workflow paused successfully", "workflow_id": str(workflow_id)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/orchestration/workflows/{workflow_id}/resume")
async def resume_workflow(workflow_id: UUID, db: Session = Depends(get_db)):
    """Resume a paused workflow."""
    orchestration_engine = get_orchestration_engine(db)
    
    try:
        await orchestration_engine.resume_workflow(workflow_id)
        return {"message": "Workflow resumed successfully", "workflow_id": str(workflow_id)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# Node Executions
@app.get("/api/orchestration/nodes/{node_id}/executions", response_model=List[NodeExecutionResponse])
async def get_node_executions(
    node_id: UUID,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    """Get execution history for a node."""
    from models import NodeExecution
    
    executions = db.query(NodeExecution).filter(
        NodeExecution.node_id == node_id
    ).order_by(NodeExecution.started_at.desc()).limit(limit).all()
    
    return executions


# Web UI endpoint
@app.get("/", response_class=HTMLResponse)
async def web_ui():
    """Serve the web UI."""
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Agent Orchestration Platform</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 40px; }
            .header { background-color: #f4f4f4; padding: 20px; border-radius: 5px; }
            .section { margin: 20px 0; }
            .button { background-color: #007bff; color: white; padding: 10px 20px; 
                     text-decoration: none; border-radius: 5px; display: inline-block; margin: 5px; }
            .button:hover { background-color: #0056b3; }
            .orchestration { background-color: #e8f4fd; padding: 15px; border-radius: 5px; margin: 10px 0; }
        </style>
    </head>
    <body>
        <div class="header">
            <h1>🤖 Agent Orchestration Platform</h1>
            <p>Event-driven system for managing human approvals and agent workflows</p>
        </div>
        
        <div class="section">
            <h2>API Documentation</h2>
            <a href="/docs" class="button">📚 Interactive API Docs</a>
            <a href="/redoc" class="button">📖 ReDoc Documentation</a>
        </div>
        
        <div class="section">
            <h2>System Status</h2>
            <a href="/health" class="button">🏥 Health Check</a>
            <a href="/metrics" class="button">📊 Metrics</a>
        </div>
        
        <div class="section">
            <h2>Human-in-the-Loop</h2>
            <a href="/api/workflows" class="button">📋 Workflows</a>
            <a href="/api/approvals" class="button">✅ Approvals</a>
            <a href="/api/events" class="button">📝 Events</a>
        </div>
        
        <div class="orchestration">
            <h2>🎯 Agent Orchestration</h2>
            <a href="/api/orchestration/templates" class="button">📋 Workflow Templates</a>
            <a href="/api/orchestration/agents" class="button">🤖 Agent Registry</a>
            <a href="/static/workflow-builder.html" class="button">🔄 Visual Workflow Builder</a>
        </div>
    </body>
    </html>
    """


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=True
    )
