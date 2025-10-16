"""Orchestration engine for executing DAG-based workflows with agent handoffs."""

import asyncio
import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from models import (
    Workflow, WorkflowNode, WorkflowEdge, NodeExecution, AgentRegistry,
    NodeType, NodeStatus, WorkflowStatus, EventType, AgentType
)
from event_system import event_bus, Event
from state_manager import StateManager
from approval_engine import ApprovalEngine


class DAGEngine:
    """Directed Acyclic Graph execution engine for workflows."""
    
    def __init__(self, db: Session):
        self.db = db
        self.state_manager = StateManager(db)
        self.approval_engine = ApprovalEngine(db)
        self.running_workflows: Dict[str, asyncio.Task] = {}
        self.node_executors: Dict[NodeType, 'NodeExecutor'] = {}
        self._register_node_executors()
    
    def _register_node_executors(self):
        """Register node executors for different node types."""
        self.node_executors[NodeType.START] = StartNodeExecutor()
        self.node_executors[NodeType.END] = EndNodeExecutor()
        self.node_executors[NodeType.AGENT] = AgentNodeExecutor()
        self.node_executors[NodeType.HUMAN_APPROVAL] = HumanApprovalNodeExecutor()
        self.node_executors[NodeType.CONDITION] = ConditionNodeExecutor()
        self.node_executors[NodeType.LOOP] = LoopNodeExecutor()
        self.node_executors[NodeType.PARALLEL] = ParallelNodeExecutor()
        self.node_executors[NodeType.MERGE] = MergeNodeExecutor()
        self.node_executors[NodeType.DELAY] = DelayNodeExecutor()
        self.node_executors[NodeType.WEBHOOK] = WebhookNodeExecutor()
    
    async def execute_workflow(self, workflow_id: UUID) -> bool:
        """Execute a workflow from start to finish."""
        try:
            # Get workflow and validate it's a DAG
            workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
            if not workflow:
                raise ValueError(f"Workflow {workflow_id} not found")
            
            # Validate DAG structure
            if not await self._validate_dag(workflow_id):
                raise ValueError(f"Workflow {workflow_id} is not a valid DAG")
            
            # Start workflow execution
            await self.state_manager.start_workflow(workflow_id)
            
            # Create execution task
            execution_task = asyncio.create_task(
                self._execute_workflow_internal(workflow_id)
            )
            self.running_workflows[str(workflow_id)] = execution_task
            
            # Wait for completion
            await execution_task
            
            return True
            
        except Exception as e:
            await self._handle_workflow_error(workflow_id, str(e))
            return False
        finally:
            # Clean up
            if str(workflow_id) in self.running_workflows:
                del self.running_workflows[str(workflow_id)]
    
    async def _execute_workflow_internal(self, workflow_id: UUID):
        """Internal workflow execution logic."""
        # Get all nodes and edges
        nodes = self.db.query(WorkflowNode).filter(
            WorkflowNode.workflow_id == workflow_id
        ).all()
        edges = self.db.query(WorkflowEdge).filter(
            WorkflowEdge.workflow_id == workflow_id
        ).all()
        
        # Build adjacency list
        graph = self._build_graph(nodes, edges)
        
        # Find start nodes
        start_nodes = [node for node in nodes if node.node_type == NodeType.START]
        if not start_nodes:
            raise ValueError("No start node found in workflow")
        
        # Execute from start nodes
        execution_id = str(uuid4())
        await self._execute_nodes_parallel(start_nodes, graph, execution_id, {})
    
    async def _execute_nodes_parallel(
        self, 
        nodes: List[WorkflowNode], 
        graph: Dict[str, List[WorkflowNode]], 
        execution_id: str,
        context: Dict[str, Any]
    ):
        """Execute multiple nodes in parallel."""
        tasks = []
        for node in nodes:
            if node.status == NodeStatus.PENDING:
                task = asyncio.create_task(
                    self._execute_node(node, graph, execution_id, context)
                )
                tasks.append(task)
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    async def _execute_node(
        self, 
        node: WorkflowNode, 
        graph: Dict[str, List[WorkflowNode]], 
        execution_id: str,
        context: Dict[str, Any]
    ):
        """Execute a single node."""
        try:
            # Update node status
            node.status = NodeStatus.RUNNING
            node.started_at = datetime.utcnow()
            self.db.commit()
            
            # Create execution record
            execution = NodeExecution(
                workflow_id=node.workflow_id,
                node_id=node.id,
                execution_id=execution_id,
                status=NodeStatus.RUNNING,
                input_data=context
            )
            self.db.add(execution)
            self.db.commit()
            
            # Emit node started event
            await event_bus.publish(Event(
                id=str(uuid4()),
                type=EventType.NODE_STARTED,
                workflow_id=node.workflow_id,
                node_id=node.id,
                data={"node_name": node.name, "node_type": node.node_type.value}
            ))
            
            # Execute the node
            executor = self.node_executors.get(node.node_type)
            if not executor:
                raise ValueError(f"No executor found for node type: {node.node_type}")
            
            output_data = await executor.execute(node, context, self.db)
            
            # Update execution record
            execution.status = NodeStatus.COMPLETED
            execution.completed_at = datetime.utcnow()
            execution.output_data = output_data
            execution.duration_ms = int((execution.completed_at - execution.started_at).total_seconds() * 1000)
            
            # Update node status
            node.status = NodeStatus.COMPLETED
            node.completed_at = datetime.utcnow()
            self.db.commit()
            
            # Emit node completed event
            await event_bus.publish(Event(
                id=str(uuid4()),
                type=EventType.NODE_COMPLETED,
                workflow_id=node.workflow_id,
                node_id=node.id,
                data={"node_name": node.name, "output_data": output_data}
            ))
            
            # Execute next nodes
            next_nodes = graph.get(str(node.id), [])
            if next_nodes:
                # Update context with output data
                updated_context = {**context, **output_data}
                await self._execute_nodes_parallel(next_nodes, graph, execution_id, updated_context)
            else:
                # Check if this is an end node or if workflow is complete
                if node.node_type == NodeType.END:
                    await self.state_manager.complete_workflow(node.workflow_id)
            
        except Exception as e:
            # Handle node execution error
            await self._handle_node_error(node, execution_id, str(e))
    
    async def _handle_node_error(self, node: WorkflowNode, execution_id: str, error: str):
        """Handle node execution error."""
        node.status = NodeStatus.FAILED
        node.error_message = error
        node.completed_at = datetime.utcnow()
        
        # Update execution record
        execution = self.db.query(NodeExecution).filter(
            NodeExecution.node_id == node.id,
            NodeExecution.execution_id == execution_id
        ).first()
        
        if execution:
            execution.status = NodeStatus.FAILED
            execution.completed_at = datetime.utcnow()
            execution.error_data = {"error": error}
            execution.duration_ms = int((execution.completed_at - execution.started_at).total_seconds() * 1000)
        
        self.db.commit()
        
        # Emit node failed event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.NODE_FAILED,
            workflow_id=node.workflow_id,
            node_id=node.id,
            data={"node_name": node.name, "error": error}
        ))
    
    async def _handle_workflow_error(self, workflow_id: UUID, error: str):
        """Handle workflow execution error."""
        workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if workflow:
            workflow.status = WorkflowStatus.FAILED
            self.db.commit()
        
        # Emit workflow error event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.ERROR_OCCURRED,
            workflow_id=workflow_id,
            data={"error": error, "type": "workflow_execution"}
        ))
    
    def _build_graph(self, nodes: List[WorkflowNode], edges: List[WorkflowEdge]) -> Dict[str, List[WorkflowNode]]:
        """Build adjacency list from nodes and edges."""
        graph = {}
        node_map = {str(node.id): node for node in nodes}
        
        for edge in edges:
            source_id = str(edge.source_node_id)
            target_id = str(edge.target_node_id)
            
            if source_id not in graph:
                graph[source_id] = []
            
            if target_id in node_map:
                graph[source_id].append(node_map[target_id])
        
        return graph
    
    async def _validate_dag(self, workflow_id: UUID) -> bool:
        """Validate that the workflow is a valid DAG (no cycles)."""
        nodes = self.db.query(WorkflowNode).filter(
            WorkflowNode.workflow_id == workflow_id
        ).all()
        edges = self.db.query(WorkflowEdge).filter(
            WorkflowEdge.workflow_id == workflow_id
        ).all()
        
        # Build graph
        graph = self._build_graph(nodes, edges)
        
        # Check for cycles using DFS
        visited = set()
        rec_stack = set()
        
        def has_cycle(node_id: str) -> bool:
            visited.add(node_id)
            rec_stack.add(node_id)
            
            for neighbor in graph.get(node_id, []):
                neighbor_id = str(neighbor.id)
                if neighbor_id not in visited:
                    if has_cycle(neighbor_id):
                        return True
                elif neighbor_id in rec_stack:
                    return True
            
            rec_stack.remove(node_id)
            return False
        
        # Check all nodes for cycles
        for node in nodes:
            node_id = str(node.id)
            if node_id not in visited:
                if has_cycle(node_id):
                    return False
        
        return True
    
    async def pause_workflow(self, workflow_id: UUID):
        """Pause a running workflow."""
        if str(workflow_id) in self.running_workflows:
            task = self.running_workflows[str(workflow_id)]
            task.cancel()
            del self.running_workflows[str(workflow_id)]
        
        # Update workflow status
        workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if workflow:
            workflow.status = WorkflowStatus.WAITING_FOR_APPROVAL
            self.db.commit()
        
        # Emit pause event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.WORKFLOW_PAUSED,
            workflow_id=workflow_id,
            data={"reason": "manual_pause"}
        ))
    
    async def resume_workflow(self, workflow_id: UUID):
        """Resume a paused workflow."""
        # Update workflow status
        workflow = self.db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if workflow:
            workflow.status = WorkflowStatus.RUNNING
            self.db.commit()
        
        # Resume execution
        await self.execute_workflow(workflow_id)
        
        # Emit resume event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.WORKFLOW_RESUMED,
            workflow_id=workflow_id,
            data={"reason": "manual_resume"}
        ))


class NodeExecutor:
    """Base class for node executors."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute a node and return output data."""
        raise NotImplementedError


class StartNodeExecutor(NodeExecutor):
    """Executor for start nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Start node just passes through the context."""
        return context


class EndNodeExecutor(NodeExecutor):
    """Executor for end nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """End node finalizes the workflow."""
        return {"workflow_completed": True, "final_context": context}


class AgentNodeExecutor(NodeExecutor):
    """Executor for agent nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute an agent node."""
        config = node.configuration or {}
        agent_name = config.get("agent_name")
        
        if not agent_name:
            raise ValueError("Agent name not specified in node configuration")
        
        # Get agent from registry
        agent = db.query(AgentRegistry).filter(
            AgentRegistry.name == agent_name,
            AgentRegistry.is_active == True
        ).first()
        
        if not agent:
            raise ValueError(f"Agent '{agent_name}' not found or not active")
        
        # Emit agent handoff event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.AGENT_HANDOFF,
            workflow_id=node.workflow_id,
            node_id=node.id,
            data={"agent_name": agent_name, "agent_type": agent.agent_type.value}
        ))
        
        # Simulate agent execution (in real implementation, this would call the actual agent)
        await asyncio.sleep(1)  # Simulate processing time
        
        # Return agent output
        return {
            "agent_name": agent_name,
            "agent_type": agent.agent_type.value,
            "processed_data": context,
            "agent_output": f"Processed by {agent_name}"
        }


class HumanApprovalNodeExecutor(NodeExecutor):
    """Executor for human approval nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute a human approval node."""
        config = node.configuration or {}
        
        # Create approval request
        approval_request = await self.approval_engine.request_approval(
            workflow_id=node.workflow_id,
            title=config.get("title", "Approval Required"),
            description=config.get("description", "Please review and approve this step."),
            ui_schema=config.get("ui_schema"),
            context=context,
            channel=config.get("channel", "web"),
            channel_id=config.get("channel_id"),
            timeout_minutes=config.get("timeout_minutes", 60)
        )
        
        # Wait for approval (this would be handled by the approval engine)
        # For now, we'll simulate waiting
        await asyncio.sleep(2)
        
        return {
            "approval_request_id": approval_request.id,
            "approved": True,  # In real implementation, this would come from the approval response
            "approval_context": context
        }


class ConditionNodeExecutor(NodeExecutor):
    """Executor for condition nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute a condition node."""
        config = node.configuration or {}
        condition = config.get("condition")
        
        if not condition:
            raise ValueError("No condition specified in node configuration")
        
        # Evaluate condition (simplified implementation)
        result = self._evaluate_condition(condition, context)
        
        return {
            "condition_result": result,
            "condition_expression": condition,
            "context": context
        }
    
    def _evaluate_condition(self, condition: str, context: Dict[str, Any]) -> bool:
        """Evaluate a condition expression."""
        # Simplified condition evaluation
        # In a real implementation, this would use a proper expression evaluator
        try:
            # Replace context variables in condition
            for key, value in context.items():
                condition = condition.replace(f"${{{key}}}", str(value))
            
            # Evaluate the condition (this is a simplified example)
            return eval(condition)
        except:
            return False


class LoopNodeExecutor(NodeExecutor):
    """Executor for loop nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute a loop node."""
        config = node.configuration or {}
        max_iterations = config.get("max_iterations", 10)
        condition = config.get("condition", "True")
        
        iterations = []
        current_context = context.copy()
        
        for i in range(max_iterations):
            # Emit loop iteration event
            await event_bus.publish(Event(
                id=str(uuid4()),
                type=EventType.LOOP_ITERATION,
                workflow_id=node.workflow_id,
                node_id=node.id,
                data={"iteration": i + 1, "max_iterations": max_iterations}
            ))
            
            # Check loop condition
            if not self._evaluate_condition(condition, current_context):
                break
            
            # Execute loop body (simplified)
            iteration_result = {
                "iteration": i + 1,
                "context": current_context.copy()
            }
            iterations.append(iteration_result)
            
            # Update context for next iteration
            current_context["loop_iteration"] = i + 1
        
        return {
            "loop_completed": True,
            "iterations": iterations,
            "total_iterations": len(iterations),
            "final_context": current_context
        }
    
    def _evaluate_condition(self, condition: str, context: Dict[str, Any]) -> bool:
        """Evaluate loop condition."""
        try:
            for key, value in context.items():
                condition = condition.replace(f"${{{key}}}", str(value))
            return eval(condition)
        except:
            return False


class ParallelNodeExecutor(NodeExecutor):
    """Executor for parallel nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute parallel branches."""
        config = node.configuration or {}
        branches = config.get("branches", [])
        
        if not branches:
            return {"parallel_completed": True, "branches": []}
        
        # Execute all branches in parallel
        tasks = []
        for i, branch in enumerate(branches):
            task = asyncio.create_task(self._execute_branch(branch, context, i))
            tasks.append(task)
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        return {
            "parallel_completed": True,
            "branches": results,
            "context": context
        }
    
    async def _execute_branch(self, branch: Dict[str, Any], context: Dict[str, Any], branch_id: int) -> Dict[str, Any]:
        """Execute a single parallel branch."""
        # Simulate branch execution
        await asyncio.sleep(1)
        return {
            "branch_id": branch_id,
            "branch_config": branch,
            "result": f"Branch {branch_id} completed"
        }


class MergeNodeExecutor(NodeExecutor):
    """Executor for merge nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute merge node to combine parallel results."""
        config = node.configuration or {}
        merge_strategy = config.get("strategy", "combine")
        
        # In a real implementation, this would merge results from parallel branches
        return {
            "merge_completed": True,
            "merge_strategy": merge_strategy,
            "merged_context": context
        }


class DelayNodeExecutor(NodeExecutor):
    """Executor for delay nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute delay node."""
        config = node.configuration or {}
        delay_seconds = config.get("delay_seconds", 1)
        
        await asyncio.sleep(delay_seconds)
        
        return {
            "delay_completed": True,
            "delay_seconds": delay_seconds,
            "context": context
        }


class WebhookNodeExecutor(NodeExecutor):
    """Executor for webhook nodes."""
    
    async def execute(self, node: WorkflowNode, context: Dict[str, Any], db: Session) -> Dict[str, Any]:
        """Execute webhook node."""
        config = node.configuration or {}
        url = config.get("url")
        method = config.get("method", "POST")
        
        if not url:
            raise ValueError("Webhook URL not specified")
        
        # In a real implementation, this would make an HTTP request
        # For now, we'll simulate it
        await asyncio.sleep(0.5)
        
        return {
            "webhook_completed": True,
            "url": url,
            "method": method,
            "response": {"status": "success", "data": context}
        }


# Global orchestration engine instance
orchestration_engine = None

def get_orchestration_engine(db: Session) -> DAGEngine:
    """Get the global orchestration engine instance."""
    global orchestration_engine
    if orchestration_engine is None:
        orchestration_engine = DAGEngine(db)
    return orchestration_engine
