"""Серверные движки Minecraft: Bedrock (BDS) и Java (Paper)."""
from .bedrock import BedrockEngine
from .java import JavaEngine

ENGINES = {"bedrock": BedrockEngine, "java": JavaEngine}


def get_engine(kind, **kw):
    try:
        cls = ENGINES[kind]
    except KeyError:
        raise ValueError(f"неизвестный движок: {kind}")
    return cls(**kw)
