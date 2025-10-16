"""Agent registry and handoff system for the orchestration platform."""

import asyncio
import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Type, Callable
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from models import AgentRegistry, AgentType, NodeExecution, NodeStatus
from event_system import event_bus, Event, EventType


class AgentInterface:
    """Base interface for all agents."""
    
    def __init__(self, name: str, agent_type: AgentType, configuration: Dict[str, Any]):
        self.name = name
        self.agent_type = agent_type
        self.configuration = configuration
        self.capabilities = []
    
    async def execute(self, input_data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the agent with given input and context."""
        raise NotImplementedError
    
    async def validate_input(self, input_data: Dict[str, Any]) -> bool:
        """Validate input data for the agent."""
        return True
    
    async def get_capabilities(self) -> List[str]:
        """Get list of agent capabilities."""
        return self.capabilities


class LLMAgent(AgentInterface):
    """LLM-based agent implementation."""
    
    def __init__(self, name: str, configuration: Dict[str, Any]):
        super().__init__(name, AgentType.LLM_AGENT, configuration)
        self.capabilities = ["text_generation", "reasoning", "analysis"]
        self.model = configuration.get("model", "gpt-3.5-turbo")
        self.prompt_template = configuration.get("prompt_template", "")
        self.max_tokens = configuration.get("max_tokens", 1000)
    
    async def execute(self, input_data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute LLM agent."""
        # In a real implementation, this would call an actual LLM API
        # For now, we'll simulate the response
        
        prompt = self._build_prompt(input_data, context)
        
        # Simulate LLM processing time
        await asyncio.sleep(1)
        
        # Simulate LLM response
        response = {
            "agent_name": self.name,
            "agent_type": "llm_agent",
            "model": self.model,
            "prompt": prompt,
            "response": f"LLM response for: {input_data.get('query', 'No query provided')}",
            "tokens_used": 150,
            "processing_time_ms": 1000
        }
        
        return response
    
    def _build_prompt(self, input_data: Dict[str, Any], context: Dict[str, Any]) -> str:
        """Build prompt from template and input data."""
        if not self.prompt_template:
            return f"Process this input: {input_data}"
        
        # Replace placeholders in template
        prompt = self.prompt_template
        for key, value in {**input_data, **context}.items():
            prompt = prompt.replace(f"${{{key}}}", str(value))
        
        return prompt


class ToolAgent(AgentInterface):
    """Tool-based agent implementation."""
    
    def __init__(self, name: str, configuration: Dict[str, Any]):
        super().__init__(name, AgentType.TOOL_AGENT, configuration)
        self.capabilities = ["tool_execution", "data_processing", "api_calls"]
        self.tools = configuration.get("tools", [])
        self.timeout = configuration.get("timeout", 30)
    
    async def execute(self, input_data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute tool agent."""
        tool_name = input_data.get("tool_name")
        tool_params = input_data.get("tool_params", {})
        
        if not tool_name:
            raise ValueError("Tool name not specified")
        
        # Find and execute the tool
        tool = self._find_tool(tool_name)
        if not tool:
            raise ValueError(f"Tool '{tool_name}' not found")
        
        # Execute tool with timeout
        try:
            result = await asyncio.wait_for(
                self._execute_tool(tool, tool_params, context),
                timeout=self.timeout
            )
            
            return {
                "agent_name": self.name,
                "agent_type": "tool_agent",
                "tool_name": tool_name,
                "tool_params": tool_params,
                "result": result,
                "execution_time_ms": 500
            }
        except asyncio.TimeoutError:
            raise ValueError(f"Tool '{tool_name}' execution timed out")
    
    def _find_tool(self, tool_name: str) -> Optional[Dict[str, Any]]:
        """Find tool by name."""
        for tool in self.tools:
            if tool.get("name") == tool_name:
                return tool
        return None
    
    async def _execute_tool(self, tool: Dict[str, Any], params: Dict[str, Any], context: Dict[str, Any]) -> Any:
        """Execute a specific tool."""
        tool_type = tool.get("type")
        
        if tool_type == "api_call":
            return await self._execute_api_tool(tool, params)
        elif tool_type == "data_transform":
            return await self._execute_data_transform_tool(tool, params, context)
        elif tool_type == "calculation":
            return await self._execute_calculation_tool(tool, params)
        else:
            raise ValueError(f"Unknown tool type: {tool_type}")
    
    async def _execute_api_tool(self, tool: Dict[str, Any], params: Dict[str, Any]) -> Dict[str, Any]:
        """Execute API call tool."""
        # Simulate API call
        await asyncio.sleep(0.5)
        return {
            "api_url": tool.get("url"),
            "method": tool.get("method", "GET"),
            "params": params,
            "response": {"status": "success", "data": "API response data"}
        }
    
    async def _execute_data_transform_tool(self, tool: Dict[str, Any], params: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute data transformation tool."""
        transform_type = tool.get("transform_type")
        input_data = params.get("data", context)
        
        if transform_type == "filter":
            filter_key = tool.get("filter_key")
            filter_value = tool.get("filter_value")
            if isinstance(input_data, list):
                result = [item for item in input_data if item.get(filter_key) == filter_value]
            else:
                result = input_data
        elif transform_type == "map":
            map_key = tool.get("map_key")
            if isinstance(input_data, list):
                result = [item.get(map_key) for item in input_data]
            else:
                result = input_data.get(map_key)
        else:
            result = input_data
        
        return {"transformed_data": result, "transform_type": transform_type}
    
    async def _execute_calculation_tool(self, tool: Dict[str, Any], params: Dict[str, Any]) -> Dict[str, Any]:
        """Execute calculation tool."""
        operation = tool.get("operation")
        values = params.get("values", [])
        
        if operation == "sum":
            result = sum(values)
        elif operation == "average":
            result = sum(values) / len(values) if values else 0
        elif operation == "max":
            result = max(values) if values else 0
        elif operation == "min":
            result = min(values) if values else 0
        else:
            raise ValueError(f"Unknown operation: {operation}")
        
        return {"result": result, "operation": operation, "values": values}


class APIAgent(AgentInterface):
    """API-based agent implementation."""
    
    def __init__(self, name: str, configuration: Dict[str, Any]):
        super().__init__(name, AgentType.API_AGENT, configuration)
        self.capabilities = ["api_integration", "external_service_call"]
        self.base_url = configuration.get("base_url")
        self.api_key = configuration.get("api_key")
        self.headers = configuration.get("headers", {})
    
    async def execute(self, input_data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute API agent."""
        endpoint = input_data.get("endpoint", "/")
        method = input_data.get("method", "GET")
        payload = input_data.get("payload", {})
        
        if not self.base_url:
            raise ValueError("Base URL not configured for API agent")
        
        # Simulate API call
        await asyncio.sleep(0.8)
        
        return {
            "agent_name": self.name,
            "agent_type": "api_agent",
            "endpoint": endpoint,
            "method": method,
            "payload": payload,
            "response": {
                "status_code": 200,
                "data": f"API response from {self.base_url}{endpoint}"
            },
            "execution_time_ms": 800
        }


class CustomAgent(AgentInterface):
    """Custom agent implementation."""
    
    def __init__(self, name: str, configuration: Dict[str, Any]):
        super().__init__(name, AgentType.CUSTOM_AGENT, configuration)
        self.capabilities = configuration.get("capabilities", ["custom_processing"])
        self.custom_logic = configuration.get("custom_logic", {})
    
    async def execute(self, input_data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute custom agent."""
        # Execute custom logic based on configuration
        logic_type = self.custom_logic.get("type", "passthrough")
        
        if logic_type == "passthrough":
            result = input_data
        elif logic_type == "transform":
            transform_rules = self.custom_logic.get("transform_rules", {})
            result = self._apply_transform(input_data, transform_rules)
        elif logic_type == "validate":
            validation_rules = self.custom_logic.get("validation_rules", {})
            result = self._apply_validation(input_data, validation_rules)
        else:
            result = input_data
        
        return {
            "agent_name": self.name,
            "agent_type": "custom_agent",
            "logic_type": logic_type,
            "result": result,
            "execution_time_ms": 300
        }
    
    def _apply_transform(self, data: Dict[str, Any], rules: Dict[str, Any]) -> Dict[str, Any]:
        """Apply transformation rules to data."""
        result = data.copy()
        for key, rule in rules.items():
            if key in result:
                if rule.get("type") == "uppercase":
                    result[key] = str(result[key]).upper()
                elif rule.get("type") == "lowercase":
                    result[key] = str(result[key]).lower()
                elif rule.get("type") == "multiply":
                    result[key] = result[key] * rule.get("factor", 1)
        return result
    
    def _apply_validation(self, data: Dict[str, Any], rules: Dict[str, Any]) -> Dict[str, Any]:
        """Apply validation rules to data."""
        validation_results = {}
        for key, rule in rules.items():
            if key in data:
                value = data[key]
                if rule.get("required") and not value:
                    validation_results[key] = {"valid": False, "error": "Required field is empty"}
                elif rule.get("type") == "number" and not isinstance(value, (int, float)):
                    validation_results[key] = {"valid": False, "error": "Value must be a number"}
                elif rule.get("type") == "string" and not isinstance(value, str):
                    validation_results[key] = {"valid": False, "error": "Value must be a string"}
                else:
                    validation_results[key] = {"valid": True}
        
        return {"validation_results": validation_results, "data": data}


class AgentRegistryManager:
    """Manager for agent registry and handoffs."""
    
    def __init__(self, db: Session):
        self.db = db
        self.agent_instances: Dict[str, AgentInterface] = {}
        self.agent_factories: Dict[AgentType, Type[AgentInterface]] = {
            AgentType.LLM_AGENT: LLMAgent,
            AgentType.TOOL_AGENT: ToolAgent,
            AgentType.API_AGENT: APIAgent,
            AgentType.CUSTOM_AGENT: CustomAgent
        }
        self._load_agents()
    
    def _load_agents(self):
        """Load all active agents from database."""
        agents = self.db.query(AgentRegistry).filter(AgentRegistry.is_active == True).all()
        for agent in agents:
            self._create_agent_instance(agent)
    
    def _create_agent_instance(self, agent: AgentRegistry) -> AgentInterface:
        """Create an agent instance from database record."""
        factory = self.agent_factories.get(agent.agent_type)
        if not factory:
            raise ValueError(f"No factory found for agent type: {agent.agent_type}")
        
        instance = factory(agent.name, agent.configuration or {})
        instance.capabilities = agent.capabilities or []
        self.agent_instances[agent.name] = instance
        return instance
    
    async def register_agent(
        self,
        name: str,
        agent_type: AgentType,
        description: Optional[str] = None,
        configuration: Optional[Dict[str, Any]] = None,
        capabilities: Optional[Dict[str, Any]] = None
    ) -> AgentRegistry:
        """Register a new agent."""
        # Check if agent already exists
        existing = self.db.query(AgentRegistry).filter(AgentRegistry.name == name).first()
        if existing:
            raise ValueError(f"Agent '{name}' already exists")
        
        # Create agent record
        agent = AgentRegistry(
            name=name,
            agent_type=agent_type,
            description=description,
            configuration=configuration or {},
            capabilities=capabilities or {}
        )
        
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        
        # Create agent instance
        self._create_agent_instance(agent)
        
        return agent
    
    async def unregister_agent(self, name: str) -> bool:
        """Unregister an agent."""
        agent = self.db.query(AgentRegistry).filter(AgentRegistry.name == name).first()
        if not agent:
            return False
        
        # Deactivate agent
        agent.is_active = False
        self.db.commit()
        
        # Remove from instances
        if name in self.agent_instances:
            del self.agent_instances[name]
        
        return True
    
    async def get_agent(self, name: str) -> Optional[AgentInterface]:
        """Get an agent instance by name."""
        return self.agent_instances.get(name)
    
    async def list_agents(self, agent_type: Optional[AgentType] = None) -> List[AgentRegistry]:
        """List all active agents."""
        query = self.db.query(AgentRegistry).filter(AgentRegistry.is_active == True)
        if agent_type:
            query = query.filter(AgentRegistry.agent_type == agent_type)
        return query.all()
    
    async def execute_agent(
        self,
        agent_name: str,
        input_data: Dict[str, Any],
        context: Dict[str, Any],
        node_id: Optional[UUID] = None,
        workflow_id: Optional[UUID] = None
    ) -> Dict[str, Any]:
        """Execute an agent with input data and context."""
        agent = await self.get_agent(agent_name)
        if not agent:
            raise ValueError(f"Agent '{agent_name}' not found or not active")
        
        # Validate input
        if not await agent.validate_input(input_data):
            raise ValueError(f"Invalid input for agent '{agent_name}'")
        
        # Emit agent handoff event
        if workflow_id and node_id:
            await event_bus.publish(Event(
                id=str(uuid4()),
                type=EventType.AGENT_HANDOFF,
                workflow_id=workflow_id,
                node_id=node_id,
                data={
                    "agent_name": agent_name,
                    "agent_type": agent.agent_type.value,
                    "input_data": input_data
                }
            ))
        
        # Execute agent
        start_time = datetime.utcnow()
        try:
            result = await agent.execute(input_data, context)
            execution_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            # Add execution metadata
            result["execution_time_ms"] = execution_time
            result["execution_timestamp"] = start_time.isoformat()
            
            return result
            
        except Exception as e:
            # Emit error event
            if workflow_id and node_id:
                await event_bus.publish(Event(
                    id=str(uuid4()),
                    type=EventType.NODE_FAILED,
                    workflow_id=workflow_id,
                    node_id=node_id,
                    data={
                        "agent_name": agent_name,
                        "error": str(e),
                        "error_type": "agent_execution"
                    }
                ))
            raise
    
    async def get_agent_capabilities(self, agent_name: str) -> List[str]:
        """Get capabilities of an agent."""
        agent = await self.get_agent(agent_name)
        if not agent:
            return []
        return await agent.get_capabilities()
    
    async def update_agent_configuration(
        self,
        agent_name: str,
        configuration: Dict[str, Any]
    ) -> bool:
        """Update agent configuration."""
        agent = self.db.query(AgentRegistry).filter(AgentRegistry.name == agent_name).first()
        if not agent:
            return False
        
        # Update database record
        agent.configuration = configuration
        agent.updated_at = datetime.utcnow()
        self.db.commit()
        
        # Update agent instance
        if agent_name in self.agent_instances:
            self.agent_instances[agent_name].configuration = configuration
        
        return True


# Global agent registry manager instance
agent_registry_manager = None

def get_agent_registry_manager(db: Session) -> AgentRegistryManager:
    """Get the global agent registry manager instance."""
    global agent_registry_manager
    if agent_registry_manager is None:
        agent_registry_manager = AgentRegistryManager(db)
    return agent_registry_manager
