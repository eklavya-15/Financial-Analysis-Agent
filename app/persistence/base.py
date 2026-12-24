from dataclasses import is_dataclass, asdict
from datetime import date, datetime


def json_default(obj):
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Object of type {obj.__class__.__name__} is not JSON serializable")


def serialize_dataclass_or_return(obj):
    if hasattr(obj, "model_dump"):  # Pydantic v2
        return obj.model_dump()
    if is_dataclass(obj):
        return asdict(obj)
    return obj
