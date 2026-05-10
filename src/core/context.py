"""
Shared context object with defined schema for inter-agent communication.
All agents communicate through this context, not directly.
"""

from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4
import json


@dataclass
class ToolCall:
    """Record of a tool invocation with full audit trail."""
    tool_name: str
    input_data: Dict[str, Any]
    output_data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    latency_ms: float = 0.0
    timestamp: datetime = field(default_factory=datetime.utcnow)
    retry_count: int = 0
    was_accepted: bool = False  # Did the agent accept/use this result?
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "input_data": self.input_data,
            "output_data": self.output_data,
            "error": self.error,
            "latency_ms": self.latency_ms,
            "timestamp": self.timestamp.isoformat(),
            "retry_count": self.retry_count,
            "was_accepted": self.was_accepted,
        }


@dataclass
class Claim:
    """A claim with confidence score and source citation."""
    text: str
    confidence: float  # 0.0-1.0
    source_agent: str
    source_chunks: List[str] = field(default_factory=list)
    agreeing_agents: List[str] = field(default_factory=list)
    disagreeing_agents: List[str] = field(default_factory=list)
    disagreement_details: Optional[str] = None


@dataclass
class AgentOutput:
    """Structured output from an agent."""
    agent_id: str
    task_type: str  # decomposition, retrieval, critique, synthesis
    output_text: str
    claims: List[Claim] = field(default_factory=list)
    tool_calls: List[ToolCall] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "task_type": self.task_type,
            "output_text": self.output_text,
            "claims": [{"text": c.text, "confidence": c.confidence, 
                       "source_agent": c.source_agent, "source_chunks": c.source_chunks} 
                      for c in self.claims],
            "tool_calls": [tc.to_dict() for tc in self.tool_calls],
            "timestamp": self.timestamp.isoformat(),
            "metadata": self.metadata,
        }


@dataclass
class SubTask:
    """A decomposed subtask with explicit dependencies."""
    task_id: str
    description: str
    task_type: str  # query, filter, aggregate, compute, etc.
    dependencies: List[str] = field(default_factory=list)  # task_ids
    completed: bool = False
    result: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "description": self.description,
            "task_type": self.task_type,
            "dependencies": self.dependencies,
            "completed": self.completed,
            "result": self.result,
        }


class SharedContext:
    """
    Central context object shared by all agents.
    Agents do NOT call each other directly - all communication goes through here.
    Orchestrator mediates all handoffs.
    """
    
    def __init__(self, job_id: str, user_query: str):
        self.job_id: str = job_id
        self.user_query: str = user_query
        self.creation_time: datetime = datetime.utcnow()
        
        # Agent outputs
        self.agent_outputs: List[AgentOutput] = []
        
        # Decomposition results
        self.subtasks: List[SubTask] = []
        
        # Retrieved chunks
        self.retrieved_chunks: Dict[str, List[Dict[str, Any]]] = {}
        
        # Synthesis results
        self.final_answer: Optional[str] = None
        self.provenance_map: Dict[str, List[Tuple[str, str]]] = {}  # sentence -> [(agent, chunk)]
        
        # Contradictions
        self.contradictions: List[Dict[str, Any]] = []
        
        # Metadata
        self.metadata: Dict[str, Any] = {
            "routing_decisions": [],
            "context_budget_used": 0,
            "total_tool_calls": 0,
            "total_retries": 0,
        }
    
    def add_agent_output(self, output: AgentOutput) -> None:
        """Add output from an agent."""
        self.agent_outputs.append(output)
        self.metadata["total_tool_calls"] += len(output.tool_calls)
    
    def add_subtasks(self, subtasks: List[SubTask]) -> None:
        """Add decomposed subtasks."""
        self.subtasks.extend(subtasks)
    
    def mark_subtask_complete(self, task_id: str, result: str) -> None:
        """Mark a subtask as complete."""
        for task in self.subtasks:
            if task.task_id == task_id:
                task.completed = True
                task.result = result
                break
    
    def get_pending_subtasks(self) -> List[SubTask]:
        """Get subtasks that can execute (all dependencies complete)."""
        pending = []
        for task in self.subtasks:
            if not task.completed:
                # Check if all dependencies are complete
                deps_complete = all(
                    self._find_subtask(dep).completed 
                    for dep in task.dependencies
                )
                if deps_complete:
                    pending.append(task)
        return pending
    
    def _find_subtask(self, task_id: str) -> Optional[SubTask]:
        """Find a subtask by ID."""
        for task in self.subtasks:
            if task.task_id == task_id:
                return task
        return None
    
    def log_routing_decision(self, decision: str, justification: str) -> None:
        """Log a routing decision with justification."""
        self.metadata["routing_decisions"].append({
            "decision": decision,
            "justification": justification,
            "timestamp": datetime.utcnow().isoformat(),
        })
    
    def add_contradiction(self, agent1: str, claim1: str, agent2: str, claim2: str, 
                         resolution: str) -> None:
        """Record a contradiction and its resolution."""
        self.contradictions.append({
            "agent1": agent1,
            "claim1": claim1,
            "agent2": agent2,
            "claim2": claim2,
            "resolution": resolution,
            "timestamp": datetime.utcnow().isoformat(),
        })
    
    def set_final_answer(self, answer: str, provenance_map: Dict[str, List[Tuple[str, str]]]) -> None:
        """Set the final answer with provenance map."""
        self.final_answer = answer
        self.provenance_map = provenance_map
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert context to dictionary for storage/transmission."""
        return {
            "job_id": self.job_id,
            "user_query": self.user_query,
            "creation_time": self.creation_time.isoformat(),
            "agent_outputs": [ao.to_dict() for ao in self.agent_outputs],
            "subtasks": [s.to_dict() for s in self.subtasks],
            "final_answer": self.final_answer,
            "provenance_map": self.provenance_map,
            "contradictions": self.contradictions,
            "metadata": self.metadata,
        }
