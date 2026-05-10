"""
Structured logging with consistent schema for all events.
Timestamp, agent ID, event type, hashes, latency, token count, policy violations.
"""

import json
import logging
import hashlib
from typing import Any, Dict, Optional, List
from datetime import datetime
from enum import Enum
import structlog


class EventType(str, Enum):
    """Types of events to log."""
    AGENT_START = "agent_start"
    AGENT_END = "agent_end"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    DECOMPOSITION = "decomposition"
    RETRIEVAL = "retrieval"
    CRITIQUE = "critique"
    SYNTHESIS = "synthesis"
    CONTRADICTION = "contradiction"
    CONTEXT_COMPRESSION = "context_compression"
    BUDGET_VIOLATION = "budget_violation"
    ROUTING_DECISION = "routing_decision"
    EVAL_START = "eval_start"
    EVAL_END = "eval_end"


def hash_content(content: Any) -> str:
    """Generate SHA256 hash of content."""
    if isinstance(content, dict) or isinstance(content, list):
        content_str = json.dumps(content, sort_keys=True, default=str)
    else:
        content_str = str(content)
    
    return hashlib.sha256(content_str.encode()).hexdigest()[:16]


class StructuredLogger:
    """
    Centralized structured logging with consistent schema.
    All logs are queryable and machine-readable.
    """
    
    def __init__(self, log_level: str = "INFO"):
        # Use structlog for structured logging
        structlog.configure(
            processors=[
                structlog.stdlib.filter_by_level,
                structlog.stdlib.add_logger_name,
                structlog.stdlib.add_log_level,
                structlog.stdlib.PositionalArgumentsFormatter(),
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.procesors.UnicodeDecoder(),
                structlog.processors.JSONRenderer()
            ],
            context_class=dict,
            logger_factory=structlog.stdlib.LoggerFactory(),
            cache_logger_on_first_use=True,
        )
        
        self.logger = structlog.get_logger()
        self.events: List[Dict[str, Any]] = []
    
    def log_event(
        self,
        event_type: EventType,
        agent_id: str,
        timestamp: Optional[datetime] = None,
        input_data: Optional[Any] = None,
        output_data: Optional[Any] = None,
        latency_ms: float = 0.0,
        token_count: int = 0,
        policy_violations: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        tool_name: Optional[str] = None,
        retry_count: int = 0,
    ) -> Dict[str, Any]:
        """
        Log a structured event with complete audit trail.
        
        Schema:
        - timestamp (ISO 8601)
        - agent_id
        - event_type
        - input_hash (SHA256)
        - output_hash (SHA256)
        - latency_ms
        - token_count
        - policy_violations (list)
        - tool_name (optional)
        - retry_count
        - metadata (optional)
        """
        
        timestamp = timestamp or datetime.utcnow()
        
        event = {
            "timestamp": timestamp.isoformat(),
            "agent_id": agent_id,
            "event_type": event_type.value,
            "input_hash": hash_content(input_data) if input_data else None,
            "output_hash": hash_content(output_data) if output_data else None,
            "latency_ms": latency_ms,
            "token_count": token_count,
            "policy_violations": policy_violations or [],
            "tool_name": tool_name,
            "retry_count": retry_count,
            "metadata": metadata or {},
        }
        
        # Store event for queryability
        self.events.append(event)
        
        # Also log via structlog
        log_dict = event.copy()
        log_dict["input"] = input_data
        log_dict["output"] = output_data
        
        if policy_violations:
            self.logger.warning("policy_violation", **log_dict)
        else:
            self.logger.info("event", **log_dict)
        
        return event
    
    def log_agent_start(self, agent_id: str, task_type: str, input_data: Any) -> None:
        """Log start of agent execution."""
        self.log_event(
            event_type=EventType.AGENT_START,
            agent_id=agent_id,
            input_data=input_data,
            metadata={"task_type": task_type}
        )
    
    def log_agent_end(
        self,
        agent_id: str,
        output_data: Any,
        latency_ms: float,
        token_count: int,
        policy_violations: Optional[List[str]] = None,
    ) -> None:
        """Log completion of agent execution."""
        self.log_event(
            event_type=EventType.AGENT_END,
            agent_id=agent_id,
            output_data=output_data,
            latency_ms=latency_ms,
            token_count=token_count,
            policy_violations=policy_violations,
        )
    
    def log_tool_call(
        self,
        agent_id: str,
        tool_name: str,
        input_data: Dict[str, Any],
        latency_ms: float,
        retry_count: int = 0,
    ) -> None:
        """Log a tool call."""
        self.log_event(
            event_type=EventType.TOOL_CALL,
            agent_id=agent_id,
            input_data=input_data,
            tool_name=tool_name,
            latency_ms=latency_ms,
            retry_count=retry_count,
        )
    
    def log_tool_result(
        self,
        agent_id: str,
        tool_name: str,
        output_data: Dict[str, Any],
        was_accepted: bool,
        latency_ms: float,
    ) -> None:
        """Log tool result and whether agent accepted it."""
        self.log_event(
            event_type=EventType.TOOL_RESULT,
            agent_id=agent_id,
            output_data=output_data,
            tool_name=tool_name,
            latency_ms=latency_ms,
            metadata={"was_accepted": was_accepted}
        )
    
    def log_contradiction(
        self,
        agent1: str,
        claim1: str,
        agent2: str,
        claim2: str,
        resolution: str,
    ) -> None:
        """Log a detected contradiction and resolution."""
        self.log_event(
            event_type=EventType.CONTRADICTION,
            agent_id="orchestrator",
            input_data={
                "agent1": agent1,
                "claim1": claim1,
                "agent2": agent2,
                "claim2": claim2,
            },
            output_data={"resolution": resolution},
            metadata={
                "conflicting_agents": [agent1, agent2],
                "resolution_applied": True,
            }
        )
    
    def log_budget_violation(
        self,
        agent_id: str,
        required_tokens: int,
        available_tokens: int,
        total_budget: int,
    ) -> None:
        """Log a context budget violation."""
        self.log_event(
            event_type=EventType.BUDGET_VIOLATION,
            agent_id=agent_id,
            input_data={
                "required": required_tokens,
                "available": available_tokens,
                "total_budget": total_budget,
            },
            policy_violations=[
                f"Budget violation: needed {required_tokens} but only {available_tokens} available"
            ]
        )
    
    def log_routing_decision(
        self,
        routing_decision: str,
        justification: str,
        selected_agents: List[str],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Log a routing decision by orchestrator."""
        self.log_event(
            event_type=EventType.ROUTING_DECISION,
            agent_id="orchestrator",
            input_data={"decision": routing_decision},
            output_data={"selected_agents": selected_agents},
            metadata={
                "justification": justification,
                **(metadata or {})
            }
        )
    
    def query_events(
        self,
        event_type: Optional[EventType] = None,
        agent_id: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Query events with filters."""
        results = self.events
        
        if event_type:
            results = [e for e in results if e["event_type"] == event_type.value]
        
        if agent_id:
            results = [e for e in results if e["agent_id"] == agent_id]
        
        if start_time:
            start_iso = start_time.isoformat()
            results = [e for e in results if e["timestamp"] >= start_iso]
        
        if end_time:
            end_iso = end_time.isoformat()
            results = [e for e in results if e["timestamp"] <= end_iso]
        
        return results
    
    def get_execution_trace(self, job_id: str) -> List[Dict[str, Any]]:
        """Get full execution trace for a job (all events in order)."""
        # In production, this would filter by job_id from database
        return self.events
    
    def get_policy_violations(self) -> List[Dict[str, Any]]:
        """Get all policy violations."""
        return [e for e in self.events if e["policy_violations"]]
