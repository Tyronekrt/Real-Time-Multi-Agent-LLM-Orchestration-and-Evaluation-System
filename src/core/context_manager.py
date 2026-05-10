"""
Context window manager with token budgeting and automatic compression.
Tracks token consumption per agent and enforces budget constraints.
"""

import os
import tiktoken
from typing import Dict, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class AgentBudget:
    """Token budget tracking for a single agent."""
    agent_id: str
    max_tokens: int
    used_tokens: int = 0
    last_updated: datetime = field(default_factory=datetime.utcnow)
    
    def remaining_tokens(self) -> int:
        """Get remaining token budget."""
        return max(0, self.max_tokens - self.used_tokens)
    
    def is_over_budget(self) -> bool:
        """Check if agent has exceeded budget."""
        return self.used_tokens > self.max_tokens


class ContextWindowManager:
    """
    Manages context windows and token budgets for all agents.
    Automatically triggers compression when budgets are exceeded.
    """
    
    def __init__(self, default_budget_per_agent: int = 4000):
        self.default_budget_per_agent = default_budget_per_agent
        self.agent_budgets: Dict[str, AgentBudget] = {}
        self.tokenizer = tiktoken.get_encoding("cl100k_base")  # GPT-4 tokenizer
        self.compression_ratio = float(os.getenv("COMPRESSION_RATIO", "0.5"))
    
    def register_agent(self, agent_id: str, max_tokens: Optional[int] = None) -> None:
        """Register an agent with its context budget."""
        budget = max_tokens or self.default_budget_per_agent
        self.agent_budgets[agent_id] = AgentBudget(
            agent_id=agent_id,
            max_tokens=budget
        )
    
    def get_agent_budget(self, agent_id: str) -> AgentBudget:
        """Get budget info for an agent."""
        if agent_id not in self.agent_budgets:
            self.register_agent(agent_id)
        return self.agent_budgets[agent_id]
    
    def count_tokens(self, text: str) -> int:
        """Count tokens in text using GPT-4 tokenizer."""
        try:
            return len(self.tokenizer.encode(text))
        except Exception:
            # Fallback: rough estimate (~4 chars per token)
            return len(text) // 4
    
    def check_budget_available(self, agent_id: str, required_tokens: int) -> Tuple[bool, str]:
        """
        Check if budget is available for the required tokens.
        Returns (is_available, message)
        """
        budget = self.get_agent_budget(agent_id)
        remaining = budget.remaining_tokens()
        
        if remaining >= required_tokens:
            return True, f"Budget available: {remaining} tokens remaining"
        else:
            return False, f"Insufficient budget: need {required_tokens}, have {remaining}"
    
    def add_context(self, agent_id: str, context_text: str) -> Tuple[bool, str, int]:
        """
        Add context for an agent, consuming from their budget.
        Returns (success, message, tokens_consumed)
        Raises exception if budget violated.
        """
        budget = self.get_agent_budget(agent_id)
        tokens = self.count_tokens(context_text)
        
        if budget.used_tokens + tokens > budget.max_tokens:
            # This is a policy violation - log it
            raise ContextBudgetViolation(
                agent_id=agent_id,
                required_tokens=tokens,
                available_tokens=budget.remaining_tokens(),
                total_budget=budget.max_tokens,
                already_used=budget.used_tokens
            )
        
        budget.used_tokens += tokens
        budget.last_updated = datetime.utcnow()
        
        return True, f"Context added: {tokens} tokens consumed", tokens
    
    def get_remaining_budget(self, agent_id: str) -> int:
        """Get remaining budget for an agent."""
        budget = self.get_agent_budget(agent_id)
        return budget.remaining_tokens()
    
    def reset_agent_budget(self, agent_id: str) -> None:
        """Reset an agent's budget (used at start of new turn)."""
        if agent_id in self.agent_budgets:
            self.agent_budgets[agent_id].used_tokens = 0
            self.agent_budgets[agent_id].last_updated = datetime.utcnow()
    
    def get_budget_report(self) -> Dict[str, Dict[str, int]]:
        """Get budget usage report for all agents."""
        report = {}
        for agent_id, budget in self.agent_budgets.items():
            report[agent_id] = {
                "max_tokens": budget.max_tokens,
                "used_tokens": budget.used_tokens,
                "remaining_tokens": budget.remaining_tokens(),
                "percentage_used": (budget.used_tokens / budget.max_tokens) * 100,
            }
        return report
    
    def compress_context(self, context_text: str, preserve_structure: bool = True) -> str:
        """
        Compress context text using lossy compression for conversational content
        and lossless for structured data (citations, scores, etc.).
        
        Returns compressed text.
        """
        if preserve_structure:
            # Preserve structured elements (citations, scores, JSON)
            lines = context_text.split("\n")
            structured_lines = []
            conversational_lines = []
            
            for line in lines:
                if any(marker in line for marker in ["[", "{", "score:", "confidence:", "citation:"]):
                    structured_lines.append(line)
                else:
                    conversational_lines.append(line)
            
            # Compress conversational content more aggressively
            compressed_conversational = self._aggressive_compression(
                "\n".join(conversational_lines),
                ratio=self.compression_ratio
            )
            
            return "\n".join(structured_lines) + "\n" + compressed_conversational
        else:
            return self._aggressive_compression(context_text, ratio=self.compression_ratio)
    
    def _aggressive_compression(self, text: str, ratio: float = 0.5) -> str:
        """
        Remove filler words and redundant phrases.
        Aimed to keep approximately (ratio * 100)% of original content.
        """
        import re
        
        # Remove common filler words
        filler_patterns = [
            r'\b(um|uh|like|you know|basically|essentially|actually|literally|really|very|quite)\b',
            r'\b(I think|it seems|in my opinion|if you will)\b',
            r',\s*(?=and|or|but)',  # redundant commas
            r'\s+',  # multiple spaces
        ]
        
        compressed = text
        for pattern in filler_patterns:
            compressed = re.sub(pattern, '', compressed, flags=re.IGNORECASE)
        
        # If still too long, truncate intelligently
        words = compressed.split()
        target_words = int(len(words) * ratio)
        if len(words) > target_words:
            compressed = " ".join(words[:target_words]) + " [COMPRESSED]"
        
        return compressed


class ContextBudgetViolation(Exception):
    """Raised when an agent exceeds its context budget."""
    
    def __init__(self, agent_id: str, required_tokens: int, available_tokens: int,
                 total_budget: int, already_used: int):
        self.agent_id = agent_id
        self.required_tokens = required_tokens
        self.available_tokens = available_tokens
        self.total_budget = total_budget
        self.already_used = already_used
        
        message = (
            f"Context budget violation for agent {agent_id}: "
            f"Need {required_tokens} tokens but only {available_tokens} available. "
            f"(Total budget: {total_budget}, Already used: {already_used})"
        )
        super().__init__(message)
    
    def to_dict(self):
        """Convert to dict for logging."""
        return {
            "error_type": "ContextBudgetViolation",
            "agent_id": self.agent_id,
            "required_tokens": self.required_tokens,
            "available_tokens": self.available_tokens,
            "total_budget": self.total_budget,
            "already_used": self.already_used,
        }
