"""Example usage of the Human-in-the-Loop system."""

import asyncio
import json
from datetime import datetime, timedelta
from uuid import uuid4

import httpx


class HumanInLoopClient:
    """Client for interacting with the Human-in-the-Loop system."""
    
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.client = httpx.AsyncClient()
    
    async def create_workflow(self, name: str, description: str = None, context: dict = None):
        """Create a new workflow."""
        response = await self.client.post(
            f"{self.base_url}/api/workflows",
            json={
                "name": name,
                "description": description,
                "context": context or {},
                "timeout_minutes": 60
            }
        )
        response.raise_for_status()
        return response.json()
    
    async def start_workflow(self, workflow_id: str):
        """Start a workflow."""
        response = await self.client.post(
            f"{self.base_url}/api/workflows/{workflow_id}/start"
        )
        response.raise_for_status()
        return response.json()
    
    async def request_approval(
        self,
        workflow_id: str,
        title: str,
        description: str = None,
        channel: str = "web",
        channel_id: str = None,
        ui_schema: dict = None
    ):
        """Request approval for a workflow step."""
        response = await self.client.post(
            f"{self.base_url}/api/approvals",
            json={
                "workflow_id": workflow_id,
                "title": title,
                "description": description,
                "channel": channel,
                "channel_id": channel_id,
                "ui_schema": ui_schema,
                "timeout_minutes": 30
            }
        )
        response.raise_for_status()
        return response.json()
    
    async def respond_to_approval(
        self,
        approval_id: str,
        status: str,
        feedback: str = None,
        responded_by: str = None
    ):
        """Respond to an approval request."""
        response = await self.client.post(
            f"{self.base_url}/api/approvals/{approval_id}/respond",
            json={
                "approval_request_id": approval_id,
                "status": status,
                "feedback": feedback,
                "responded_by": responded_by
            }
        )
        response.raise_for_status()
        return response.json()
    
    async def get_workflow_state(self, workflow_id: str):
        """Get workflow state."""
        response = await self.client.get(
            f"{self.base_url}/api/workflows/{workflow_id}/state"
        )
        response.raise_for_status()
        return response.json()
    
    async def get_approval_ui(self, approval_id: str):
        """Get approval UI configuration."""
        response = await self.client.get(
            f"{self.base_url}/api/approvals/{approval_id}/ui"
        )
        response.raise_for_status()
        return response.json()
    
    async def complete_workflow(self, workflow_id: str):
        """Complete a workflow."""
        response = await self.client.post(
            f"{self.base_url}/api/workflows/{workflow_id}/complete"
        )
        response.raise_for_status()
        return response.json()
    
    async def rollback_workflow(self, workflow_id: str, reason: str = None):
        """Rollback a workflow."""
        response = await self.client.post(
            f"{self.base_url}/api/workflows/{workflow_id}/rollback",
            params={"reason": reason} if reason else {}
        )
        response.raise_for_status()
        return response.json()
    
    async def get_health(self):
        """Get system health."""
        response = await self.client.get(f"{self.base_url}/health")
        response.raise_for_status()
        return response.json()
    
    async def close(self):
        """Close the client."""
        await self.client.aclose()


async def example_purchase_approval_workflow():
    """Example: Purchase approval workflow."""
    print("🛒 Starting Purchase Approval Workflow Example")
    print("=" * 50)
    
    client = HumanInLoopClient()
    
    try:
        # 1. Create workflow
        print("1. Creating purchase workflow...")
        workflow = await client.create_workflow(
            name="Purchase Approval Workflow",
            description="Workflow for approving purchase requests",
            context={
                "department": "IT",
                "budget": 5000,
                "category": "hardware"
            }
        )
        workflow_id = workflow["id"]
        print(f"   ✅ Workflow created: {workflow_id}")
        
        # 2. Start workflow
        print("2. Starting workflow...")
        await client.start_workflow(workflow_id)
        print("   ✅ Workflow started")
        
        # 3. Request budget approval
        print("3. Requesting budget approval...")
        budget_approval = await client.request_approval(
            workflow_id=workflow_id,
            title="Budget Approval Required",
            description="This purchase exceeds the department budget limit. Manager approval required.",
            ui_schema={
                "type": "form",
                "title": "Budget Approval",
                "fields": [
                    {
                        "name": "decision",
                        "type": "radio",
                        "label": "Decision",
                        "required": True,
                        "options": [
                            {"value": "approve", "label": "Approve Purchase"},
                            {"value": "reject", "label": "Reject Purchase"}
                        ]
                    },
                    {
                        "name": "budget_override",
                        "type": "number",
                        "label": "Budget Override Amount",
                        "required": False,
                        "placeholder": "Enter override amount if approving"
                    },
                    {
                        "name": "feedback",
                        "type": "textarea",
                        "label": "Comments",
                        "required": False,
                        "placeholder": "Add any comments or conditions..."
                    }
                ]
            }
        )
        budget_approval_id = budget_approval["id"]
        print(f"   ✅ Budget approval requested: {budget_approval_id}")
        
        # 4. Get approval UI
        print("4. Getting approval UI configuration...")
        ui_config = await client.get_approval_ui(budget_approval_id)
        print(f"   ✅ UI Configuration: {json.dumps(ui_config, indent=2)}")
        
        # 5. Simulate approval response
        print("5. Simulating approval response...")
        await asyncio.sleep(2)  # Simulate thinking time
        approval_response = await client.respond_to_approval(
            approval_id=budget_approval_id,
            status="approved",
            feedback="Approved with budget override. Please ensure proper documentation.",
            responded_by="manager@company.com"
        )
        print(f"   ✅ Approval response: {approval_response}")
        
        # 6. Request technical approval
        print("6. Requesting technical approval...")
        tech_approval = await client.request_approval(
            workflow_id=workflow_id,
            title="Technical Specification Review",
            description="Please review the technical specifications and compatibility requirements.",
            ui_schema={
                "type": "form",
                "title": "Technical Review",
                "fields": [
                    {
                        "name": "decision",
                        "type": "radio",
                        "label": "Technical Decision",
                        "required": True,
                        "options": [
                            {"value": "approve", "label": "Technically Sound"},
                            {"value": "reject", "label": "Technical Issues Found"}
                        ]
                    },
                    {
                        "name": "compatibility_check",
                        "type": "checkbox",
                        "label": "Compatibility Verified",
                        "required": True
                    },
                    {
                        "name": "technical_notes",
                        "type": "textarea",
                        "label": "Technical Notes",
                        "required": False,
                        "placeholder": "Any technical considerations or recommendations..."
                    }
                ]
            }
        )
        tech_approval_id = tech_approval["id"]
        print(f"   ✅ Technical approval requested: {tech_approval_id}")
        
        # 7. Simulate technical approval
        print("7. Simulating technical approval...")
        await asyncio.sleep(1)
        tech_response = await client.respond_to_approval(
            approval_id=tech_approval_id,
            status="approved",
            feedback="All technical requirements met. Compatible with existing infrastructure.",
            responded_by="tech-lead@company.com"
        )
        print(f"   ✅ Technical approval response: {tech_response}")
        
        # 8. Complete workflow
        print("8. Completing workflow...")
        await client.complete_workflow(workflow_id)
        print("   ✅ Workflow completed successfully!")
        
        # 9. Get final workflow state
        print("9. Getting final workflow state...")
        final_state = await client.get_workflow_state(workflow_id)
        print(f"   ✅ Final state: {json.dumps(final_state, indent=2)}")
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
    finally:
        await client.close()


async def example_rollback_scenario():
    """Example: Rollback scenario."""
    print("\n🔄 Starting Rollback Scenario Example")
    print("=" * 50)
    
    client = HumanInLoopClient()
    
    try:
        # 1. Create workflow
        print("1. Creating workflow for rollback test...")
        workflow = await client.create_workflow(
            name="Rollback Test Workflow",
            description="Testing rollback functionality"
        )
        workflow_id = workflow["id"]
        print(f"   ✅ Workflow created: {workflow_id}")
        
        # 2. Start workflow
        print("2. Starting workflow...")
        await client.start_workflow(workflow_id)
        print("   ✅ Workflow started")
        
        # 3. Request approval
        print("3. Requesting approval...")
        approval = await client.request_approval(
            workflow_id=workflow_id,
            title="Test Approval",
            description="This approval will be rolled back"
        )
        approval_id = approval["id"]
        print(f"   ✅ Approval requested: {approval_id}")
        
        # 4. Rollback workflow
        print("4. Rolling back workflow...")
        rollback_result = await client.rollback_workflow(
            workflow_id=workflow_id,
            reason="Testing rollback functionality"
        )
        print(f"   ✅ Rollback result: {rollback_result}")
        
        # 5. Check workflow state
        print("5. Checking workflow state after rollback...")
        state = await client.get_workflow_state(workflow_id)
        print(f"   ✅ State after rollback: {json.dumps(state, indent=2)}")
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
    finally:
        await client.close()


async def example_timeout_scenario():
    """Example: Timeout scenario."""
    print("\n⏰ Starting Timeout Scenario Example")
    print("=" * 50)
    
    client = HumanInLoopClient()
    
    try:
        # 1. Create workflow with short timeout
        print("1. Creating workflow with short timeout...")
        workflow = await client.create_workflow(
            name="Timeout Test Workflow",
            description="Testing timeout functionality",
            context={"timeout_test": True}
        )
        workflow_id = workflow["id"]
        print(f"   ✅ Workflow created: {workflow_id}")
        
        # 2. Start workflow
        print("2. Starting workflow...")
        await client.start_workflow(workflow_id)
        print("   ✅ Workflow started")
        
        # 3. Request approval with very short timeout
        print("3. Requesting approval with 5-second timeout...")
        approval = await client.request_approval(
            workflow_id=workflow_id,
            title="Quick Approval Test",
            description="This approval will timeout quickly",
            timeout_minutes=0.1  # 6 seconds
        )
        approval_id = approval["id"]
        print(f"   ✅ Approval requested: {approval_id}")
        
        # 4. Wait for timeout
        print("4. Waiting for timeout...")
        await asyncio.sleep(10)  # Wait longer than timeout
        
        # 5. Check workflow state
        print("5. Checking workflow state after timeout...")
        state = await client.get_workflow_state(workflow_id)
        print(f"   ✅ State after timeout: {json.dumps(state, indent=2)}")
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
    finally:
        await client.close()


async def main():
    """Run all examples."""
    print("🚀 Human-in-the-Loop System Examples")
    print("=" * 60)
    
    # Check if system is running
    client = HumanInLoopClient()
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
    await example_purchase_approval_workflow()
    await example_rollback_scenario()
    await example_timeout_scenario()
    
    print("\n🎉 All examples completed!")
    print("Check the system logs and metrics for detailed information.")


if __name__ == "__main__":
    asyncio.run(main())
