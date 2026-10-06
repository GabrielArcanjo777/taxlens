"""Interface comum dos coletores. Cada fonte de notas (QR Code, gov.br, web service) implementa esta classe."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..modelos import Nota


class ErroColeta(Exception):
    pass


class ErroDefinitivo(ErroColeta):
    """Tentar de novo não adianta (foto sem QR Code, link fora do governo, arquivo grande demais)."""


class Coletor(ABC):
    nome: str = "coletor"

    @abstractmethod
    def coletar(self, entrada: str) -> list[Nota]:
        """Recebe a entrada da fonte (URL, arquivo, etc.) e devolve as notas encontradas."""
