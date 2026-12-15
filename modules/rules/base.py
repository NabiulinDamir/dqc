from abc import ABC, abstractmethod
from typing import List
from utils.Document import DocumentBlock, BlockClassifiedType

class ValidationError:
    """Класс для хранения информации об ошибке."""
    def __init__(self, block: DocumentBlock, message: str, severity: str = "error"):
        self.block = block
        self.message = message
        self.severity = severity # "error", "warning", "info"

class BaseRule(ABC):
    """Базовый класс для всех правил проверки."""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Название правила (для отчета)."""
        pass

    @abstractmethod
    def validate(self, blocks: List[DocumentBlock]) -> List[ValidationError]:
        """Основная логика проверки. Возвращает список найденных ошибок."""
        pass