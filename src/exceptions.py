class AIServiceError(Exception):
    """Raised when the external AI service cannot complete a request."""
    pass

class AgentExecutionError(Exception):
    """Raised when an agent cannot complete its execution."""
    pass

class UnknownToolError(Exception):
    """Raised when an unregistered tool is requested."""
    pass