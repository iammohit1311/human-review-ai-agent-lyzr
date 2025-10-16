"""Event-driven system for the Human-in-the-Loop workflow."""

import asyncio
import json
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional
from uuid import UUID

import redis
from pydantic import BaseModel

from config import settings
from models import EventType, EventLog, Base
from database import get_db


class Event(BaseModel):
    """Event model for the event system."""
    id: str
    type: EventType
    workflow_id: Optional[UUID] = None
    approval_request_id: Optional[UUID] = None
    data: Dict[str, Any] = {}
    timestamp: datetime = datetime.utcnow()
    retry_count: int = 0
    max_retries: int = 3


class EventHandler:
    """Base class for event handlers."""
    
    def __init__(self, event_type: EventType):
        self.event_type = event_type
    
    async def handle(self, event: Event) -> bool:
        """Handle an event. Return True if successful, False otherwise."""
        raise NotImplementedError


class EventBus:
    """Central event bus for asynchronous communication."""
    
    def __init__(self):
        self.redis_client = None
        self.redis_available = False
        self.handlers: Dict[EventType, List[EventHandler]] = {}
        self.running = False
        
        # Try to connect to Redis, but don't fail if it's not available
        try:
            self.redis_client = redis.from_url(settings.redis_url)
            self.redis_client.ping()  # Test connection
            self.redis_available = True
        except Exception as e:
            print(f"Redis not available, running in database-only mode: {e}")
            self.redis_available = False
    
    def register_handler(self, handler: EventHandler):
        """Register an event handler."""
        if handler.event_type not in self.handlers:
            self.handlers[handler.event_type] = []
        self.handlers[handler.event_type].append(handler)
    
    async def publish(self, event: Event):
        """Publish an event to the bus."""
        # Store in database for persistence (always available)
        await self._store_event(event)
        
        # Try to publish to Redis if available
        if self.redis_available and self.redis_client:
            try:
                event_data = event.model_dump_json()
                await asyncio.get_event_loop().run_in_executor(
                    None, 
                    self.redis_client.lpush, 
                    f"events:{event.type.value}", 
                    event_data
                )
            except Exception as e:
                print(f"Failed to publish to Redis: {e}")
                self.redis_available = False
    
    async def _store_event(self, event: Event):
        """Store event in database for persistence."""
        db = next(get_db())
        try:
            event_log = EventLog(
                workflow_id=event.workflow_id,
                approval_request_id=event.approval_request_id,
                event_type=event.type,
                event_data=event.data
            )
            db.add(event_log)
            db.commit()
        finally:
            db.close()
    
    async def subscribe(self, event_type: EventType):
        """Subscribe to events of a specific type."""
        if not self.redis_available:
            # If Redis is not available, just sleep and skip subscription
            while self.running:
                await asyncio.sleep(1)
            return
            
        while self.running:
            try:
                # Blocking pop from Redis list
                result = await asyncio.get_event_loop().run_in_executor(
                    None,
                    self.redis_client.brpop,
                    f"events:{event_type.value}",
                    1  # 1 second timeout
                )
                
                if result:
                    _, event_data = result
                    event = Event.model_validate_json(event_data)
                    await self._handle_event(event)
                    
            except Exception as e:
                print(f"Error in event subscription: {e}")
                self.redis_available = False
                await asyncio.sleep(1)
    
    async def _handle_event(self, event: Event):
        """Handle an event by calling registered handlers."""
        handlers = self.handlers.get(event.type, [])
        
        for handler in handlers:
            try:
                success = await handler.handle(event)
                if not success and event.retry_count < event.max_retries:
                    event.retry_count += 1
                    await asyncio.sleep(settings.retry_delay)
                    await self.publish(event)
            except Exception as e:
                print(f"Error handling event {event.id}: {e}")
                if event.retry_count < event.max_retries:
                    event.retry_count += 1
                    await asyncio.sleep(settings.retry_delay)
                    await self.publish(event)
    
    async def start(self):
        """Start the event bus."""
        self.running = True
        tasks = []
        
        # Start subscription tasks for each event type
        for event_type in EventType:
            task = asyncio.create_task(self.subscribe(event_type))
            tasks.append(task)
        
        await asyncio.gather(*tasks)
    
    async def stop(self):
        """Stop the event bus."""
        self.running = False


# Global event bus instance
event_bus = EventBus()


class WorkflowEventHandler(EventHandler):
    """Handler for workflow-related events."""
    
    def __init__(self):
        super().__init__(EventType.WORKFLOW_STARTED)
    
    async def handle(self, event: Event) -> bool:
        """Handle workflow started event."""
        print(f"Workflow {event.workflow_id} started")
        return True


class ApprovalEventHandler(EventHandler):
    """Handler for approval-related events."""
    
    def __init__(self):
        super().__init__(EventType.APPROVAL_REQUESTED)
    
    async def handle(self, event: Event) -> bool:
        """Handle approval requested event."""
        print(f"Approval requested for workflow {event.workflow_id}")
        return True


class RollbackEventHandler(EventHandler):
    """Handler for rollback events."""
    
    def __init__(self):
        super().__init__(EventType.WORKFLOW_ROLLBACK)
    
    async def handle(self, event: Event) -> bool:
        """Handle workflow rollback event."""
        print(f"Rolling back workflow {event.workflow_id}")
        return True


# Register default handlers
event_bus.register_handler(WorkflowEventHandler())
event_bus.register_handler(ApprovalEventHandler())
event_bus.register_handler(RollbackEventHandler())
