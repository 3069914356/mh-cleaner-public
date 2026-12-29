"""梦幻账号成长投资助手本地档案、知识检索与个人资料库。"""

__version__ = "9.3.0"

from .database import SCHEMA_VERSION, connect_database, initialize_database
from .knowledge_database import KNOWLEDGE_SCHEMA_VERSION, initialize_knowledge_database
from .knowledge_repository import KnowledgeRepository
from .repository import GrowthRepository, ValidationError

__all__ = [
    "__version__",
    "SCHEMA_VERSION",
    "GrowthRepository",
    "KNOWLEDGE_SCHEMA_VERSION",
    "KnowledgeRepository",
    "ValidationError",
    "connect_database",
    "initialize_database",
    "initialize_knowledge_database",
]
