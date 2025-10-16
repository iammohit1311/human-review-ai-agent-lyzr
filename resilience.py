"""Resilience layer for handling retries, timeouts, and error recovery."""

import asyncio
import functools
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Type, Union
from uuid import UUID, uuid4

from sqlalchemy.orm import Session
from sqlalchemy import text

from config import settings
from models import Workflow, ApprovalRequest, WorkflowStatus, ApprovalStatus, EventType
from event_system import Event, event_bus


class RetryConfig:
    """Configuration for retry behavior."""
    
    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        exponential_base: float = 2.0,
        jitter: bool = True
    ):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.exponential_base = exponential_base
        self.jitter = jitter


class CircuitBreaker:
    """Circuit breaker pattern implementation."""
    
    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: int = 60,
        expected_exception: Type[Exception] = Exception
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.expected_exception = expected_exception
        
        self.failure_count = 0
        self.last_failure_time = None
        self.state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
    
    def can_execute(self) -> bool:
        """Check if the circuit breaker allows execution."""
        if self.state == "CLOSED":
            return True
        elif self.state == "OPEN":
            if time.time() - self.last_failure_time > self.recovery_timeout:
                self.state = "HALF_OPEN"
                return True
            return False
        else:  # HALF_OPEN
            return True
    
    def record_success(self):
        """Record a successful execution."""
        self.failure_count = 0
        self.state = "CLOSED"
    
    def record_failure(self):
        """Record a failed execution."""
        self.failure_count += 1
        self.last_failure_time = time.time()
        
        if self.failure_count >= self.failure_threshold:
            self.state = "OPEN"


def retry_with_backoff(
    retry_config: Optional[RetryConfig] = None,
    exceptions: tuple = (Exception,)
):
    """Decorator for retrying functions with exponential backoff."""
    if retry_config is None:
        retry_config = RetryConfig()
    
    def decorator(func: Callable):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None
            
            for attempt in range(retry_config.max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    
                    if attempt == retry_config.max_retries:
                        break
                    
                    # Calculate delay with exponential backoff
                    delay = min(
                        retry_config.base_delay * (retry_config.exponential_base ** attempt),
                        retry_config.max_delay
                    )
                    
                    # Add jitter to prevent thundering herd
                    if retry_config.jitter:
                        delay *= (0.5 + 0.5 * time.time() % 1)
                    
                    await asyncio.sleep(delay)
            
            raise last_exception
        
        return wrapper
    return decorator


def circuit_breaker(
    failure_threshold: int = 5,
    recovery_timeout: int = 60,
    expected_exception: Type[Exception] = Exception
):
    """Decorator for circuit breaker pattern."""
    breaker = CircuitBreaker(failure_threshold, recovery_timeout, expected_exception)
    
    def decorator(func: Callable):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            if not breaker.can_execute():
                raise Exception("Circuit breaker is OPEN")
            
            try:
                result = await func(*args, **kwargs)
                breaker.record_success()
                return result
            except expected_exception as e:
                breaker.record_failure()
                raise e
        
        return wrapper
    return decorator


class TimeoutManager:
    """Manages timeouts for workflows and approval requests."""
    
    def __init__(self, db: Session):
        self.db = db
    
    async def check_workflow_timeouts(self):
        """Check for timed out workflows."""
        now = datetime.utcnow()
        
        timed_out_workflows = self.db.query(Workflow).filter(
            Workflow.timeout_at <= now,
            Workflow.status.in_([WorkflowStatus.RUNNING, WorkflowStatus.WAITING_FOR_APPROVAL])
        ).all()
        
        for workflow in timed_out_workflows:
            await self._handle_workflow_timeout(workflow)
    
    async def check_approval_timeouts(self):
        """Check for timed out approval requests."""
        now = datetime.utcnow()
        
        timed_out_requests = self.db.query(ApprovalRequest).filter(
            ApprovalRequest.timeout_at <= now,
            ApprovalRequest.status == ApprovalStatus.PENDING
        ).all()
        
        for request in timed_out_requests:
            await self._handle_approval_timeout(request)
    
    async def _handle_workflow_timeout(self, workflow: Workflow):
        """Handle a timed out workflow."""
        workflow.status = WorkflowStatus.TIMEOUT
        workflow.updated_at = datetime.utcnow()
        self.db.commit()
        
        # Emit timeout event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.APPROVAL_TIMEOUT,
            workflow_id=workflow.id,
            data={
                "timeout_at": workflow.timeout_at.isoformat(),
                "reason": "workflow_timeout"
            }
        ))
    
    async def _handle_approval_timeout(self, request: ApprovalRequest):
        """Handle a timed out approval request."""
        request.status = ApprovalStatus.TIMEOUT
        request.updated_at = datetime.utcnow()
        
        # Update workflow status
        workflow = self.db.query(Workflow).filter(
            Workflow.id == request.workflow_id
        ).first()
        if workflow:
            workflow.status = WorkflowStatus.TIMEOUT
            workflow.updated_at = datetime.utcnow()
        
        self.db.commit()
        
        # Emit timeout event
        await event_bus.publish(Event(
            id=str(uuid4()),
            type=EventType.APPROVAL_TIMEOUT,
            workflow_id=request.workflow_id,
            approval_request_id=request.id,
            data={
                "timeout_at": request.timeout_at.isoformat(),
                "reason": "approval_timeout"
            }
        ))


class HealthChecker:
    """Health check system for monitoring system components."""
    
    def __init__(self, db: Session):
        self.db = db
        self.checks: Dict[str, Callable] = {}
        self._register_default_checks()
    
    def _register_default_checks(self):
        """Register default health checks."""
        self.checks["database"] = self._check_database
        self.checks["redis"] = self._check_redis
        self.checks["workflows"] = self._check_workflows
    
    async def _check_database(self) -> Dict[str, Any]:
        """Check database connectivity."""
        try:
            self.db.execute(text("SELECT 1"))
            return {"status": "healthy", "message": "Database connection successful"}
        except Exception as e:
            return {"status": "unhealthy", "message": f"Database error: {str(e)}"}
    
    async def _check_redis(self) -> Dict[str, Any]:
        """Check Redis connectivity."""
        try:
            import redis
            client = redis.from_url(settings.redis_url)
            client.ping()
            return {"status": "healthy", "message": "Redis connection successful"}
        except Exception as e:
            return {"status": "unhealthy", "message": f"Redis error: {str(e)}"}
    
    async def _check_workflows(self) -> Dict[str, Any]:
        """Check workflow system health."""
        try:
            # Check for stuck workflows
            stuck_workflows = self.db.query(Workflow).filter(
                Workflow.status == WorkflowStatus.RUNNING,
                Workflow.updated_at < datetime.utcnow() - timedelta(hours=1)
            ).count()
            
            if stuck_workflows > 0:
                return {
                    "status": "warning",
                    "message": f"Found {stuck_workflows} potentially stuck workflows"
                }
            
            return {"status": "healthy", "message": "Workflow system is healthy"}
        except Exception as e:
            return {"status": "unhealthy", "message": f"Workflow check error: {str(e)}"}
    
    async def run_all_checks(self) -> Dict[str, Any]:
        """Run all health checks."""
        results = {}
        overall_status = "healthy"
        
        for check_name, check_func in self.checks.items():
            try:
                result = await check_func()
                results[check_name] = result
                
                if result["status"] == "unhealthy":
                    overall_status = "unhealthy"
                elif result["status"] == "warning" and overall_status == "healthy":
                    overall_status = "warning"
            except Exception as e:
                results[check_name] = {
                    "status": "unhealthy",
                    "message": f"Check failed: {str(e)}"
                }
                overall_status = "unhealthy"
        
        return {
            "overall_status": overall_status,
            "checks": results,
            "timestamp": datetime.utcnow().isoformat()
        }
    
    def register_check(self, name: str, check_func: Callable):
        """Register a custom health check."""
        self.checks[name] = check_func


class ResilienceManager:
    """Main resilience manager that coordinates all resilience features."""
    
    def __init__(self, db: Session):
        self.db = db
        self.timeout_manager = TimeoutManager(db)
        self.health_checker = HealthChecker(db)
        self.running = False
    
    async def start_background_tasks(self):
        """Start background resilience tasks."""
        self.running = True
        
        # Start timeout checking task
        timeout_task = asyncio.create_task(self._timeout_checker())
        
        # Start health checking task
        health_task = asyncio.create_task(self._health_checker())
        
        await asyncio.gather(timeout_task, health_task)
    
    async def _timeout_checker(self):
        """Background task to check for timeouts."""
        while self.running:
            try:
                await self.timeout_manager.check_workflow_timeouts()
                await self.timeout_manager.check_approval_timeouts()
                await asyncio.sleep(30)  # Check every 30 seconds
            except Exception as e:
                print(f"Error in timeout checker: {e}")
                await asyncio.sleep(60)  # Wait longer on error
    
    async def _health_checker(self):
        """Background task to run health checks."""
        while self.running:
            try:
                health_status = await self.health_checker.run_all_checks()
                if health_status["overall_status"] != "healthy":
                    print(f"Health check warning: {health_status}")
                await asyncio.sleep(300)  # Check every 5 minutes
            except Exception as e:
                print(f"Error in health checker: {e}")
                await asyncio.sleep(300)
    
    async def stop(self):
        """Stop background tasks."""
        self.running = False
