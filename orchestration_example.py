"""Comprehensive example demonstrating the complete Agent Orchestration Platform."""

import asyncio
import json
from datetime import datetime
from uuid import uuid4

import httpx


class OrchestrationClient:
    """Client for interacting with the Agent Orchestration Platform."""
    
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.client = httpx.AsyncClient()
    
    async def register_agents(self):
        """Register various types of agents."""
        print("🤖 Registering Agents...")
        
        agents = [
            {
                "name": "data_analyzer",
                "agent_type": "llm_agent",
                "description": "Analyzes data and provides insights",
                "configuration": {
                    "model": "gpt-3.5-turbo",
                    "prompt_template": "Analyze the following data: ${data}",
                    "max_tokens": 500
                },
                "capabilities": ["data_analysis", "insight_generation"]
            },
            {
                "name": "data_classifier",
                "agent_type": "tool_agent",
                "description": "Classifies data into categories",
                "configuration": {
                    "tools": [
                        {
                            "name": "classify",
                            "type": "data_transform",
                            "transform_type": "filter"
                        }
                    ]
                },
                "capabilities": ["data_classification", "filtering"]
            },
            {
                "name": "recommendation_engine",
                "agent_type": "custom_agent",
                "description": "Generates recommendations based on analysis",
                "configuration": {
                    "custom_logic": {
                        "type": "transform",
                        "transform_rules": {
                            "priority": {"type": "uppercase"},
                            "score": {"type": "multiply", "factor": 10}
                        }
                    }
                },
                "capabilities": ["recommendation_generation"]
            },
            {
                "name": "action_executor",
                "agent_type": "api_agent",
                "description": "Executes actions via external APIs",
                "configuration": {
                    "base_url": "https://api.example.com",
                    "api_key": "your-api-key",
                    "headers": {"Content-Type": "application/json"}
                },
                "capabilities": ["api_integration", "action_execution"]
            }
        ]
        
        for agent_data in agents:
            try:
                response = await self.client.post(
                    f"{self.base_url}/api/orchestration/agents",
                    json=agent_data
                )
                response.raise_for_status()
                print(f"   ✅ Registered agent: {agent_data['name']}")
            except Exception as e:
                print(f"   ❌ Failed to register agent {agent_data['name']}: {e}")
    
    async def create_workflow_from_template(self, template_name: str, workflow_name: str):
        """Create a workflow from a template."""
        print(f"📋 Creating workflow '{workflow_name}' from template '{template_name}'...")
        
        # Get templates
        response = await self.client.get(f"{self.base_url}/api/orchestration/templates")
        templates = response.json()
        
        # Find the template
        template = next((t for t in templates if t["name"] == template_name), None)
        if not template:
            raise ValueError(f"Template '{template_name}' not found")
        
        # Create workflow from template
        response = await self.client.post(
            f"{self.base_url}/api/orchestration/templates/{template['id']}/create-workflow",
            params={
                "workflow_name": workflow_name,
                "workflow_description": f"Workflow created from {template_name} template",
                "timeout_minutes": 60
            }
        )
        response.raise_for_status()
        workflow = response.json()
        
        print(f"   ✅ Created workflow: {workflow['id']}")
        return workflow
    
    async def execute_workflow(self, workflow_id: str):
        """Execute a workflow."""
        print(f"🚀 Executing workflow: {workflow_id}")
        
        response = await self.client.post(
            f"{self.base_url}/api/orchestration/workflows/{workflow_id}/execute"
        )
        response.raise_for_status()
        result = response.json()
        
        print(f"   ✅ Workflow execution result: {result}")
        return result
    
    async def get_workflow_state(self, workflow_id: str):
        """Get workflow state."""
        response = await self.client.get(
            f"{self.base_url}/api/workflows/{workflow_id}/state"
        )
        response.raise_for_status()
        return response.json()
    
    async def get_workflow_nodes(self, workflow_id: str):
        """Get workflow nodes."""
        response = await self.client.get(
            f"{self.base_url}/api/orchestration/workflows/{workflow_id}/nodes"
        )
        response.raise_for_status()
        return response.json()
    
    async def get_workflow_edges(self, workflow_id: str):
        """Get workflow edges."""
        response = await self.client.get(
            f"{self.base_url}/api/orchestration/workflows/{workflow_id}/edges"
        )
        response.raise_for_status()
        return response.json()
    
    async def list_agents(self):
        """List registered agents."""
        response = await self.client.get(f"{self.base_url}/api/orchestration/agents")
        response.raise_for_status()
        return response.json()
    
    async def list_templates(self):
        """List workflow templates."""
        response = await self.client.get(f"{self.base_url}/api/orchestration/templates")
        response.raise_for_status()
        return response.json()
    
    async def close(self):
        """Close the client."""
        await self.client.aclose()


async def example_multi_agent_workflow():
    """Example: Multi-agent collaboration workflow."""
    print("🎯 Multi-Agent Collaboration Workflow Example")
    print("=" * 60)
    
    client = OrchestrationClient()
    
    try:
        # 1. Register agents
        await client.register_agents()
        
        # 2. List available templates
        print("\n📋 Available Templates:")
        templates = await client.list_templates()
        for template in templates:
            print(f"   - {template['name']}: {template['description']}")
        
        # 3. Create workflow from multi-agent template
        workflow = await client.create_workflow_from_template(
            "Multi-Agent Collaboration",
            "Customer Support Analysis Workflow"
        )
        workflow_id = workflow["id"]
        
        # 4. Show workflow structure
        print(f"\n🏗️ Workflow Structure:")
        nodes = await client.get_workflow_nodes(workflow_id)
        edges = await client.get_workflow_edges(workflow_id)
        
        print("   Nodes:")
        for node in nodes:
            print(f"     - {node['name']} ({node['node_type']})")
        
        print("   Edges:")
        for edge in edges:
            print(f"     - {edge['source_node_id']} → {edge['target_node_id']}")
        
        # 5. Execute workflow
        print(f"\n🚀 Executing Workflow...")
        await client.execute_workflow(workflow_id)
        
        # 6. Monitor workflow state
        print(f"\n📊 Workflow State:")
        await asyncio.sleep(2)  # Wait for execution to start
        state = await client.get_workflow_state(workflow_id)
        print(f"   Status: {state.get('status', 'Unknown')}")
        
        # 7. List registered agents
        print(f"\n🤖 Registered Agents:")
        agents = await client.list_agents()
        for agent in agents:
            print(f"   - {agent['name']} ({agent['agent_type']}): {agent['description']}")
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
    finally:
        await client.close()


async def example_conditional_workflow():
    """Example: Conditional processing workflow."""
    print("\n🔄 Conditional Processing Workflow Example")
    print("=" * 60)
    
    client = OrchestrationClient()
    
    try:
        # 1. Create conditional workflow
        workflow = await client.create_workflow_from_template(
            "Conditional Processing",
            "Order Processing Workflow"
        )
        workflow_id = workflow["id"]
        
        # 2. Show workflow structure
        print(f"\n🏗️ Conditional Workflow Structure:")
        nodes = await client.get_workflow_nodes(workflow_id)
        
        for node in nodes:
            if node['node_type'] == 'condition':
                print(f"   🔀 Condition Node: {node['name']}")
                print(f"      Condition: {node['configuration'].get('condition', 'N/A')}")
            else:
                print(f"   📦 {node['name']} ({node['node_type']})")
        
        # 3. Execute workflow
        print(f"\n🚀 Executing Conditional Workflow...")
        await client.execute_workflow(workflow_id)
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
    finally:
        await client.close()


async def example_parallel_workflow():
    """Example: Parallel processing workflow."""
    print("\n⚡ Parallel Processing Workflow Example")
    print("=" * 60)
    
    client = OrchestrationClient()
    
    try:
        # 1. Create parallel workflow
        workflow = await client.create_workflow_from_template(
            "Parallel Processing",
            "Data Processing Pipeline"
        )
        workflow_id = workflow["id"]
        
        # 2. Show parallel structure
        print(f"\n🏗️ Parallel Workflow Structure:")
        nodes = await client.get_workflow_nodes(workflow_id)
        
        parallel_node = next((n for n in nodes if n['node_type'] == 'parallel'), None)
        if parallel_node:
            print(f"   ⚡ Parallel Node: {parallel_node['name']}")
            branches = parallel_node['configuration'].get('branches', [])
            for i, branch in enumerate(branches):
                print(f"      Branch {i+1}: {branch.get('name', 'Unnamed')}")
        
        # 3. Execute workflow
        print(f"\n🚀 Executing Parallel Workflow...")
        await client.execute_workflow(workflow_id)
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
    finally:
        await client.close()


async def example_approval_workflow():
    """Example: Human approval workflow."""
    print("\n✅ Human Approval Workflow Example")
    print("=" * 60)
    
    client = OrchestrationClient()
    
    try:
        # 1. Create approval workflow
        workflow = await client.create_workflow_from_template(
            "Simple Approval Workflow",
            "Document Review Workflow"
        )
        workflow_id = workflow["id"]
        
        # 2. Show approval structure
        print(f"\n🏗️ Approval Workflow Structure:")
        nodes = await client.get_workflow_nodes(workflow_id)
        
        for node in nodes:
            if node['node_type'] == 'human_approval':
                print(f"   👤 Human Approval Node: {node['name']}")
                config = node['configuration']
                print(f"      Title: {config.get('title', 'N/A')}")
                print(f"      Description: {config.get('description', 'N/A')}")
            else:
                print(f"   📦 {node['name']} ({node['node_type']})")
        
        # 3. Execute workflow (will pause at approval)
        print(f"\n🚀 Executing Approval Workflow...")
        await client.execute_workflow(workflow_id)
        
        # 4. Show that workflow is waiting for approval
        await asyncio.sleep(1)
        state = await client.get_workflow_state(workflow_id)
        print(f"   📊 Workflow Status: {state.get('status', 'Unknown')}")
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
    finally:
        await client.close()


async def main():
    """Run all orchestration examples."""
    print("🚀 Agent Orchestration Platform Examples")
    print("=" * 80)
    
    # Check if system is running
    client = OrchestrationClient()
    try:
        health = await client.get_health()
        print(f"System Health: {health['status']}")
        print(f"Uptime: {health['metrics']['system_uptime_seconds']:.2f} seconds")
    except Exception as e:
        print(f"❌ Cannot connect to system: {e}")
        print("Please make sure the system is running on http://localhost:8000")
        return
    finally:
        await client.close()
    
    # Run examples
    await example_multi_agent_workflow()
    await example_conditional_workflow()
    await example_parallel_workflow()
    await example_approval_workflow()
    
    print("\n🎉 All orchestration examples completed!")
    print("Check the system logs and metrics for detailed information.")
    print("\n📚 Next Steps:")
    print("   1. Visit http://localhost:8000/docs for API documentation")
    print("   2. Explore workflow templates at /api/orchestration/templates")
    print("   3. Register custom agents at /api/orchestration/agents")
    print("   4. Build custom workflows using the API")


if __name__ == "__main__":
    asyncio.run(main())
