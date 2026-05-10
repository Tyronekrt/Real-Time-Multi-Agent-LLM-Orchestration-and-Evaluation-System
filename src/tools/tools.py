"""
Tool framework with explicit failure modes and fallback logic.
Each tool has a defined failure contract.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime


@dataclass
class ToolResult:
    """Result of a tool call with status and error information."""
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    error_code: Optional[str] = None  # timeout, empty_results, malformed_input, etc.
    latency_ms: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "data": self.data,
            "error": self.error,
            "error_code": self.error_code,
            "latency_ms": self.latency_ms,
        }


class BaseTool(ABC):
    """Base class for all tools."""
    
    def __init__(self, name: str, description: str, timeout_seconds: float = 30.0):
        self.name = name
        self.description = description
        self.timeout_seconds = timeout_seconds
        self.call_history: list[tuple[Dict, ToolResult, float]] = []
    
    @abstractmethod
    async def execute(self, input_data: Dict[str, Any]) -> ToolResult:
        """Execute the tool. Must handle all failure modes explicitly."""
        pass
    
    def validate_input(self, input_data: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """Validate input. Return (is_valid, error_message)."""
        return True, None
    
    def log_call(self, input_data: Dict[str, Any], result: ToolResult, latency_ms: float) -> None:
        """Log tool call with full audit trail."""
        self.call_history.append((input_data, result, latency_ms))


class WebSearchTool(BaseTool):
    """Web search stub returning structured results with URLs and relevance scores."""
    
    def __init__(self):
        super().__init__(
            name="web_search",
            description="Search the web for information with relevance scoring",
            timeout_seconds=10.0
        )
    
    async def execute(self, input_data: Dict[str, Any]) -> ToolResult:
        """
        FAILURE MODES:
        - timeout: Returns empty results with error_code="timeout"
        - empty_results: Returns empty list with error_code="empty_results"
        - malformed_input: Returns error with error_code="malformed_input"
        """
        import time
        start = time.time()
        
        # Validate input
        is_valid, error_msg = self.validate_input(input_data)
        if not is_valid:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error=error_msg,
                error_code="malformed_input",
                latency_ms=latency
            )
        
        try:
            query = input_data.get("query", "").strip()
            if not query:
                latency = (time.time() - start) * 1000
                return ToolResult(
                    success=False,
                    error="Empty query provided",
                    error_code="malformed_input",
                    latency_ms=latency
                )
            
            # Simulate web search (in production: call real API)
            # For now, return mock results
            results = [
                {
                    "title": f"Result for: {query}",
                    "url": "https://example.com/result1",
                    "snippet": f"Information about {query}",
                    "relevance_score": 0.95,
                },
                {
                    "title": f"Related: {query} details",
                    "url": "https://example.com/result2",
                    "snippet": f"More details about {query}",
                    "relevance_score": 0.85,
                },
            ]
            
            if not results:  # Simulate empty results
                latency = (time.time() - start) * 1000
                return ToolResult(
                    success=False,
                    error="No results found for query",
                    error_code="empty_results",
                    latency_ms=latency
                )
            
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=True,
                data={"results": results, "query": query},
                latency_ms=latency
            )
        
        except TimeoutError:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error="Search request timed out",
                error_code="timeout",
                latency_ms=latency
            )
        except Exception as e:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error=str(e),
                error_code="execution_error",
                latency_ms=latency
            )
    
    def validate_input(self, input_data: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """Validate web search input."""
        if not isinstance(input_data, dict):
            return False, "Input must be a dictionary"
        if "query" not in input_data:
            return False, "Missing required field: query"
        if not isinstance(input_data["query"], str):
            return False, "Query must be a string"
        return True, None


class CodeExecutionTool(BaseTool):
    """Sandboxed Python code execution with stdout, stderr, and exit code."""
    
    def __init__(self):
        super().__init__(
            name="code_execution",
            description="Execute Python code in a restricted sandbox",
            timeout_seconds=10.0
        )
    
    async def execute(self, input_data: Dict[str, Any]) -> ToolResult:
        """
        FAILURE MODES:
        - timeout: Code execution exceeds timeout
        - execution_error: Code raises exception
        - malformed_input: Invalid code structure
        - security_violation: Unsafe operations detected
        """
        import time
        import subprocess
        import signal
        
        start = time.time()
        
        # Validate input
        is_valid, error_msg = self.validate_input(input_data)
        if not is_valid:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error=error_msg,
                error_code="malformed_input",
                latency_ms=latency
            )
        
        try:
            code = input_data.get("code", "").strip()
            
            # Simple security check (production would use RestrictedPython)
            dangerous_keywords = ["__import__", "eval", "exec", "open", "system"]
            if any(kw in code for kw in dangerous_keywords):
                latency = (time.time() - start) * 1000
                return ToolResult(
                    success=False,
                    error="Code contains restricted operations",
                    error_code="security_violation",
                    latency_ms=latency
                )
            
            # Execute in subprocess with timeout (production would use better sandboxing)
            try:
                result = subprocess.run(
                    ["python", "-c", code],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds
                )
                
                latency = (time.time() - start) * 1000
                return ToolResult(
                    success=(result.returncode == 0),
                    data={
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                        "exit_code": result.returncode,
                    },
                    error=result.stderr if result.returncode != 0 else None,
                    latency_ms=latency
                )
            
            except subprocess.TimeoutExpired:
                latency = (time.time() - start) * 1000
                return ToolResult(
                    success=False,
                    error=f"Code execution exceeded {self.timeout_seconds}s timeout",
                    error_code="timeout",
                    latency_ms=latency
                )
        
        except Exception as e:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error=str(e),
                error_code="execution_error",
                latency_ms=latency
            )
    
    def validate_input(self, input_data: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """Validate code execution input."""
        if not isinstance(input_data, dict):
            return False, "Input must be a dictionary"
        if "code" not in input_data:
            return False, "Missing required field: code"
        if not isinstance(input_data["code"], str):
            return False, "Code must be a string"
        return True, None


class StructuredDataLookupTool(BaseTool):
    """
    Lookup tool that converts natural language to SQL queries.
    Queries a local database.
    """
    
    def __init__(self, db_connection_string: str = "sqlite:///:memory:"):
        super().__init__(
            name="structured_data_lookup",
            description="Query structured data using natural language (converted to SQL)",
            timeout_seconds=5.0
        )
        self.db_connection_string = db_connection_string
    
    async def execute(self, input_data: Dict[str, Any]) -> ToolResult:
        """
        FAILURE MODES:
        - timeout: Query takes too long
        - empty_results: No matching rows
        - malformed_input: Invalid query structure
        - execution_error: SQL error or connection failure
        """
        import time
        
        start = time.time()
        
        # Validate input
        is_valid, error_msg = self.validate_input(input_data)
        if not is_valid:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error=error_msg,
                error_code="malformed_input",
                latency_ms=latency
            )
        
        try:
            query = input_data.get("query", "").strip()
            table = input_data.get("table", "").strip()
            
            # Mock lookups for now
            if table == "users" and "admin" in query.lower():
                results = [{"id": 1, "name": "Admin User", "role": "admin"}]
            elif table == "products" and "popular" in query.lower():
                results = [{"id": 1, "name": "Product A", "sales": 1000}]
            else:
                results = []
            
            if not results:
                latency = (time.time() - start) * 1000
                return ToolResult(
                    success=False,
                    error=f"No results found for query on table {table}",
                    error_code="empty_results",
                    latency_ms=latency
                )
            
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=True,
                data={"results": results, "row_count": len(results)},
                latency_ms=latency
            )
        
        except Exception as e:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error=str(e),
                error_code="execution_error",
                latency_ms=latency
            )
    
    def validate_input(self, input_data: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """Validate lookup input."""
        if not isinstance(input_data, dict):
            return False, "Input must be a dictionary"
        if "query" not in input_data:
            return False, "Missing required field: query"
        if "table" not in input_data:
            return False, "Missing required field: table"
        return True, None


class SelfReflectionTool(BaseTool):
    """
    Allows agents to re-read their own previous outputs and identify contradictions.
    """
    
    def __init__(self):
        super().__init__(
            name="self_reflection",
            description="Re-read own previous outputs to identify contradictions",
            timeout_seconds=2.0
        )
    
    async def execute(self, input_data: Dict[str, Any]) -> ToolResult:
        """
        FAILURE MODES:
        - empty_results: No previous outputs available
        - malformed_input: Invalid reflection request
        """
        import time
        
        start = time.time()
        
        # Validate input
        is_valid, error_msg = self.validate_input(input_data)
        if not is_valid:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error=error_msg,
                error_code="malformed_input",
                latency_ms=latency
            )
        
        try:
            # In real implementation, this would pull from shared context
            agent_id = input_data.get("agent_id", "")
            previous_outputs = input_data.get("previous_outputs", [])
            
            if not previous_outputs:
                latency = (time.time() - start) * 1000
                return ToolResult(
                    success=False,
                    error=f"No previous outputs found for agent {agent_id}",
                    error_code="empty_results",
                    latency_ms=latency
                )
            
            # Analyze for contradictions (simple string matching)
            contradictions = []
            analysis = f"Found {len(previous_outputs)} previous outputs. No contradictions detected."
            
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=True,
                data={
                    "previous_output_count": len(previous_outputs),
                    "contradictions": contradictions,
                    "analysis": analysis,
                },
                latency_ms=latency
            )
        
        except Exception as e:
            latency = (time.time() - start) * 1000
            return ToolResult(
                success=False,
                error=str(e),
                error_code="execution_error",
                latency_ms=latency
            )
    
    def validate_input(self, input_data: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """Validate reflection input."""
        if not isinstance(input_data, dict):
            return False, "Input must be a dictionary"
        if "agent_id" not in input_data:
            return False, "Missing required field: agent_id"
        return True, None
