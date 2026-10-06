"""Credenciais do Meu Pluggy no cofre do sistema (Windows Credential Manager, Keychain, Secret Service).

Nunca vão para o banco SQLite, para arquivos do projeto ou para a tela.
"""

from __future__ import annotations

import contextlib
import json

SERVICO = "taxlens"
USUARIO = "meu-pluggy"


class ErroCofre(Exception):
    pass


def _keyring():
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError as e:  # pragma: no cover
        raise ErroCofre("instale o pacote keyring: pip install keyring") from e
    return keyring, KeyringError


def salvar(client_id: str, client_secret: str) -> None:
    keyring, KeyringError = _keyring()
    try:
        keyring.set_password(SERVICO, USUARIO, json.dumps({"id": client_id, "secret": client_secret}))
    except KeyringError as e:
        raise ErroCofre("não consegui usar o cofre de senhas do sistema") from e


def obter() -> tuple[str, str] | None:
    keyring, KeyringError = _keyring()
    try:
        bruto = keyring.get_password(SERVICO, USUARIO)
    except KeyringError:
        return None
    if not bruto:
        return None
    try:
        dados = json.loads(bruto)
        return dados["id"], dados["secret"]
    except (ValueError, KeyError, TypeError):
        return None


def apagar() -> None:
    keyring, KeyringError = _keyring()
    with contextlib.suppress(KeyringError):
        keyring.delete_password(SERVICO, USUARIO)
