"""amnesiac: let a model read sensitive records one at a time and forget all but an approved answer."""
from .backends import Backend, BackendError, CallableBackend, OllamaBackend
from .core import Result, RunResult, process, build_prompt, __version__
from .schema import Field, Schema, SchemaError

__all__ = ["Backend", "BackendError", "CallableBackend", "OllamaBackend", "Result", "RunResult",
           "process", "build_prompt", "Field", "Schema", "SchemaError", "__version__"]
