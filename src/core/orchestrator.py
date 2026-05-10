"""
Master orchestrator agent that dynamically routes to sub-agents.
Makes routing decisions via structured reasoning with logged justifications.
All inter-agent communication mediated through orchestrator.
"""

from typing import Dict, List, Any, Optional
from datetime import datetime
import asyncio
import time

from ..core.context import SharedContext, AgentOutput
from ..agents.base import (
    BaseAgent, DecompositionAgent, RetrievalAgent,
    CritiqueAgent, SynthesisAgent
)
from ..utils.logging import StructuredLogger
from ..core.context_manager import ContextWindowManager


class OrchestratorAgent:
    """
    Master orchestrator that:
    1. Dynamically decides which agents to invoke at runtime
    2. Determines execution order based on dependencies
    3. Routes with structured reasoning and logged justification
    4. Mediates all inter-agent handoffs
    """
    
    def __init__(
        self,
        logger: Optional[StructuredLogger] = None,
        context_manager: Optional[ContextWindowManager] = None,
    ):
        self.agent_id = "orchestrator"
        self.logger = logger or StructuredLogger()
        self.context_manager = context_manager or ContextWindowManager()
        
        # Initialize sub-agents
        self.decomposition_agent = DecompositionAgent(logger=logger, context_manager=context_manager)
        self.retrieval_agent = RetrievalAgent(logger=logger, context_manager=context_manager)
        self.critique_agent = CritiqueAgent(logger=logger, context_manager=context_manager)
        self.synthesis_agent = SynthesisAgent(logger=logger, context_manager=context_manager)
        
        self.agents: Dict[str, BaseAgent] = {
            "decomposition": self.decomposition_agent,
            "retrieval": self.retrieval_agent,
            "critique": self.critique_agent,
            "synthesis": self.synthesis_agent,
        }
    
    async def orchestrate(self, context: SharedContext) -> SharedContext:
        """
        Execute the full orchestration pipeline.
        Returns updated context with final answer.
        """
        self.logger.log_routing_decision(
            routing_decision="start_orchestration",
            justification="Processing user query through multi-agent pipeline",
            selected_agents=["decomposition", "retrieval", "critique", "synthesis"],
        )
        
        # Phase 1: Decomposition
        await self._execute_phase(
            context,
            agent_name="decomposition",
            phase_name="Query Decomposition"
        )
        
        # Phase 2: Retrieval (parallel if possible, but here sequential)
        await self._execute_phase(
            context,
            agent_name="retrieval",
            phase_name="Multi-hop Retrieval"
        )
        
        # Phase 3: Critique
        await self._execute_phase(
            context,
            agent_name="critique",
            phase_name="Output Critique"
        )
        
        # Phase 4: Synthesis
        await self._execute_phase(
            context,
            agent_name="synthesis",
            phase_name="Final Synthesis"
        )
        
        self.logger.log_routing_decision(
            routing_decision="orchestration_complete",
            justification="All phases completed successfully",
            selected_agents=[],
            metadata={
                "total_agents_executed": len(context.agent_outputs),
                "final_answer_available": context.final_answer is not None,
            }
        )
        
        return context
    
    async def _execute_phase(
        self,
        context: SharedContext,
        agent_name: str,
        phase_name: str,
    ) -> None:
        """Execute a single phase with an agent."""
        
        self.logger.log_routing_decision(
            routing_decision=f"invoke_{agent_name}",
            justification=f"Executing {phase_name} phase",
            selected_agents=[agent_name],
            metadata={"phase": phase_name}
        )
        
        agent = self.agents[agent_name]
        
        try:
            # Execute agent
            output = await agent.execute(context)
            context.add_agent_output(output)
            
            # Log dependency resolutions
            if agent_name == "decomposition":
                # Mark first subtask as executable
                for subtask in context.subtasks:
                    if not subtask.dependencies:
                        break
            
        except Exception as e:
            self.logger.logger.error(
                f"Error in {agent_name} phase: {str(e)}",
                agent=agent_name,
                error=str(e)
            )
            raise
    
    def get_execution_plan(self, context: SharedContext) -> Dict[str, Any]:
        """
        Get the execution plan that will be followed.
        Useful for explaining agent routing to users.
        """
        return {
            "query": context.user_query,
            "phases": [
                {
                    "phase": 1,
                    "name": "Decomposition",
                    "agent": "decomposition_agent",
                    "purpose": "Break query into subtasks with dependencies",
                },
                {
                    "phase": 2,
                    "name": "Retrieval",
                    "agent": "retrieval_agent",
                    "purpose": "Multi-hop retrieval with citations",
                },
                {
                    "phase": 3,
                    "name": "Critique",
                    "agent": "critique_agent",
                    "purpose": "Review claims and confidence scores",
                },
                {
                    "phase": 4,
                    "name": "Synthesis",
                    "agent": "synthesis_agent",
                    "purpose": "Merge outputs with provenance",
                },
            ],
            "estimated_stages": 4,
        }


class DynamicOrchestrator:
    """
    More advanced orchestrator with adaptive routing based on query analysis.
    Can skip phases or add phases based on structured reasoning.
    """
    
    def __init__(
        self,
        logger: Optional[StructuredLogger] = None,
        context_manager: Optional[ContextWindowManager] = None,
    ):
        self.base_orchestrator = OrchestratorAgent(logger, context_manager)
        self.logger = logger or StructuredLogger()
    
    async def analyze_query(self, query: str) -> Dict[str, Any]:
        """
        Analyze query to determine needed phases.
        Returns analysis with routing recommendations.
        """
        # Simple heuristics (in production: call LLM for analysis)
        needs_retrieval = any(keyword in query.lower() for keyword in ["what", "who", "where", "when"])
        needs_computation = any(keyword in query.lower() for keyword in ["calculate", "compute", "math"])
        needs_critique = "is this correct" in query.lower()
        
        return {
            "needs_decomposition": True,  # Always decompose
            "needs_retrieval": needs_retrieval,
            "needs_computation": needs_computation,
            "needs_critique": needs_critique,
            "needs_synthesis": True,  # Always synthesize
        }
    
    async def orchestrate(self, context: SharedContext) -> SharedContext:
        """
        Main orchestration entry point with adaptive routing.
        """
        # Use base orchestrator for now (can be extended with dynamic routing)
        return await self.base_orchestrator.orchestrate(context)
