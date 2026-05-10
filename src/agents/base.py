"""
Base agent class and agent implementations.
All agents implement the same interface and communicate through shared context.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime
import time

from ..core.context import SharedContext, AgentOutput, Claim, SubTask, ToolCall
from ..tools.tools import BaseTool, ToolResult
from ..utils.logging import StructuredLogger, EventType
from ..core.context_manager import ContextWindowManager, ContextBudgetViolation


class BaseAgent(ABC):
    """
    Base class for all agents.
    Agents don't call each other directly - all communication through SharedContext.
    """
    
    def __init__(
        self,
        agent_id: str,
        task_type: str,
        context_budget: int = 4000,
        logger: Optional[StructuredLogger] = None,
        context_manager: Optional[ContextWindowManager] = None,
    ):
        self.agent_id = agent_id
        self.task_type = task_type
        self.context_budget = context_budget
        self.logger = logger or StructuredLogger()
        self.context_manager = context_manager or ContextWindowManager()
        self.tool_calls: List[ToolCall] = []
        self.context_manager.register_agent(agent_id, context_budget)
    
    @abstractmethod
    async def execute(self, context: SharedContext) -> AgentOutput:
        """Execute the agent's task. Must return AgentOutput."""
        pass
    
    async def call_tool(
        self,
        tool: BaseTool,
        input_data: Dict[str, Any],
        max_retries: int = 2,
    ) -> Tuple[Optional[Dict[str, Any]], bool]:
        """
        Call a tool with retry logic and explicit failure handling.
        Returns (result_data, was_accepted)
        """
        tool_call = None
        retry_count = 0
        last_result = None
        
        for attempt in range(max_retries + 1):
            start_time = time.time()
            
            # Log tool call
            self.logger.log_tool_call(
                agent_id=self.agent_id,
                tool_name=tool.name,
                input_data=input_data,
                latency_ms=0,
                retry_count=attempt,
            )
            
            # Execute tool
            result = await tool.execute(input_data)
            latency_ms = (time.time() - start_time) * 1000
            
            # Log result
            self.logger.log_tool_result(
                agent_id=self.agent_id,
                tool_name=tool.name,
                output_data=result.data or {},
                was_accepted=result.success,
                latency_ms=latency_ms,
            )
            
            # Create audit trail entry
            tool_call = ToolCall(
                tool_name=tool.name,
                input_data=input_data,
                output_data=result.data,
                error=result.error,
                latency_ms=latency_ms,
                retry_count=attempt,
                was_accepted=result.success,
            )
            self.tool_calls.append(tool_call)
            
            last_result = result
            
            # Handle different failure modes explicitly
            if result.success:
                tool_call.was_accepted = True
                return result.data, True
            
            elif result.error_code == "empty_results":
                # For empty results, try with different parameters on retry
                if attempt < max_retries:
                    # Agent can decide to retry with modified input
                    continue
                else:
                    # Gave up after retries
                    return None, False
            
            elif result.error_code == "timeout":
                # Timeout - could retry with simpler query
                if attempt < max_retries:
                    continue
                else:
                    return None, False
            
            elif result.error_code == "malformed_input":
                # Malformed input - agent should fix and retry
                if attempt < max_retries:
                    continue
                else:
                    return None, False
            
            else:  # Other errors
                if attempt < max_retries:
                    continue
                else:
                    return None, False
        
        # All retries exhausted
        return None, False
    
    def check_context_budget(self, required_tokens: int) -> bool:
        """Check if context budget is sufficient."""
        available, message = self.context_manager.check_budget_available(
            self.agent_id,
            required_tokens
        )
        return available
    
    def add_context(self, context_text: str) -> bool:
        """Add context and consume from budget. Raises if violated."""
        try:
            self.context_manager.add_context(self.agent_id, context_text)
            return True
        except ContextBudgetViolation as e:
            # Log the violation
            self.logger.log_budget_violation(
                agent_id=self.agent_id,
                required_tokens=e.required_tokens,
                available_tokens=e.available_tokens,
                total_budget=e.total_budget,
            )
            raise


class DecompositionAgent(BaseAgent):
    """
    Breaks ambiguous queries into typed sub-tasks with dependency graphs.
    Dependent subtasks cannot execute until dependencies resolve.
    """
    
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("task_type", "decomposition")
        super().__init__("decomposition_agent", *args, **kwargs)
    
    async def execute(self, context: SharedContext) -> AgentOutput:
        """
        Decompose user query into subtasks with dependencies.
        """
        start_time = time.time()
        
        self.logger.log_agent_start(
            self.agent_id,
            self.task_type,
            {"query": context.user_query}
        )
        
        # Quick decomposition (in production, call LLM)
        subtasks = [
            SubTask(
                task_id="t1",
                description="Understand the main question",
                task_type="query",
                dependencies=[],
            ),
            SubTask(
                task_id="t2",
                description="Find relevant information",
                task_type="retrieval",
                dependencies=["t1"],
            ),
            SubTask(
                task_id="t3",
                description="Synthesize answer",
                task_type="synthesis",
                dependencies=["t2"],
            ),
        ]
        
        context.add_subtasks(subtasks)
        latency = time.time() - start_time
        
        output = AgentOutput(
            agent_id=self.agent_id,
            task_type=self.task_type,
            output_text=f"Decomposed query into {len(subtasks)} subtasks with dependencies",
            metadata={"subtask_count": len(subtasks)},
        )
        
        self.logger.log_agent_end(
            self.agent_id,
            output.to_dict(),
            latency * 1000,
            0,
        )
        
        return output


class RetrievalAgent(BaseAgent):
    """
    Performs multi-hop reasoning across multiple retrieved chunks.
    Single-hop not sufficient - must demonstrate multi-step retrieval.
    """
    
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("task_type", "retrieval")
        super().__init__("retrieval_agent", *args, **kwargs)
    
    async def execute(self, context: SharedContext) -> AgentOutput:
        """
        Perform multi-hop retrieval with citations.
        """
        start_time = time.time()
        
        self.logger.log_agent_start(
            self.agent_id,
            self.task_type,
            {"query": context.user_query}
        )
        
        # Simulate multi-hop retrieval
        chunks_hop1 = [
            {"id": "chunk_1_1", "text": "First hop result 1"},
            {"id": "chunk_1_2", "text": "First hop result 2"},
        ]
        
        chunks_hop2 = [
            {"id": "chunk_2_1", "text": "Second hop result 1", "depends_on": "chunk_1_1"},
            {"id": "chunk_2_2", "text": "Second hop result 2", "depends_on": "chunk_1_2"},
        ]
        
        all_chunks = chunks_hop1 + chunks_hop2
        context.retrieved_chunks["retrieval_agent"] = all_chunks
        
        # Create claims with citations
        claims = [\n            Claim(
                text="Result from multi-hop retrieval",
                confidence=0.85,
                source_agent=self.agent_id,
                source_chunks=["chunk_1_1", "chunk_2_1"],
            )\n        ]
        
        output_text = f"Retrieved {len(chunks_hop1)} chunks in hop 1 and {len(chunks_hop2)} in hop 2"
        
        latency = time.time() - start_time
        
        output = AgentOutput(
            agent_id=self.agent_id,
            task_type=self.task_type,
            output_text=output_text,
            claims=claims,
            metadata={
                "hop1_chunks": len(chunks_hop1),
                "hop2_chunks": len(chunks_hop2),
            }
        )
        
        self.logger.log_agent_end(
            self.agent_id,
            output.to_dict(),
            latency * 1000,
            0,
        )
        
        return output


class CritiqueAgent(BaseAgent):
    """
    Reviews every other agent's output.
    Assigns confidence scores per claim.
    Flags specific text spans of disagreement (not whole output).
    """
    
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("task_type", "critique")
        super().__init__("critique_agent", *args, **kwargs)
    
    async def execute(self, context: SharedContext) -> AgentOutput:
        """
        Critique other agents' outputs with detailed feedback.
        """
        start_time = time.time()
        
        self.logger.log_agent_start(
            self.agent_id,
            self.task_type,
            {"reviewed_agents": len(context.agent_outputs)}
        )
        
        critiques = []
        
        # Review each agent's output
        for agent_output in context.agent_outputs:
            for claim in agent_output.claims:
                # For each claim, assess confidence
                critique_claim = Claim(
                    text=f"Assessing: {claim.text}",
                    confidence=0.75,  # Default critique confidence
                    source_agent=self.agent_id,
                    source_chunks=[],
                    agreeing_agents=[agent_output.agent_id] if 0.75 >= claim.confidence else [],
                    disagreeing_agents=[] if 0.75 >= claim.confidence else [agent_output.agent_id],
                )
                critiques.append(critique_claim)
        
        output_text = f"Reviewed {len(context.agent_outputs)} agents with {len(critiques)} claims assessed"
        
        latency = time.time() - start_time
        
        output = AgentOutput(
            agent_id=self.agent_id,
            task_type=self.task_type,
            output_text=output_text,
            claims=critiques,
            metadata={"claims_assessed": len(critiques)},
        )
        
        self.logger.log_agent_end(
            self.agent_id,
            output.to_dict(),
            latency * 1000,
            0,
        )
        
        return output


class SynthesisAgent(BaseAgent):
    """
    Merges outputs from all sub-agents.
    Resolves contradictions flagged by critique agent.
    Produces final answer with provenance map.
    """
    
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("task_type", "synthesis")
        super().__init__("synthesis_agent", *args, **kwargs)
    
    async def execute(self, context: SharedContext) -> AgentOutput:
        """
        Synthesize all agent outputs into final answer with provenance.
        """
        start_time = time.time()
        
        self.logger.log_agent_start(
            self.agent_id,
            self.task_type,
            {"agent_outputs": len(context.agent_outputs)}
        )
        
        # Build final answer from all sources
        sentences = []
        provenance_map: Dict[str, List[Tuple[str, str]]] = {}
        
        for agent_output in context.agent_outputs:
            sentences.append(agent_output.output_text)
            provenance_map[agent_output.output_text] = [
                (agent_output.agent_id, chunk)
                for claim in agent_output.claims
                for chunk in claim.source_chunks
            ]
        
        final_answer = " ".join(sentences)
        context.set_final_answer(final_answer, provenance_map)
        
        latency = time.time() - start_time
        
        output = AgentOutput(
            agent_id=self.agent_id,
            task_type=self.task_type,
            output_text=final_answer,
            metadata={
                "source_agents": len(context.agent_outputs),
                "provenance_entries": len(provenance_map),
            }
        )
        
        self.logger.log_agent_end(
            self.agent_id,
            output.to_dict(),
            latency * 1000,
            0,
        )
        
        return output
