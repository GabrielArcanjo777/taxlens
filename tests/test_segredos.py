import unittest

import keyring
from keyring.backend import KeyringBackend
from keyring.errors import KeyringError, PasswordDeleteError

from taxlens import segredos


class CofreNaMemoria(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.dados = {}

    def get_password(self, servico, usuario):
        return self.dados.get((servico, usuario))

    def set_password(self, servico, usuario, senha):
        self.dados[(servico, usuario)] = senha

    def delete_password(self, servico, usuario):
        if (servico, usuario) not in self.dados:
            raise PasswordDeleteError("não existe")
        del self.dados[(servico, usuario)]


class CofreQuebrado(CofreNaMemoria):
    def get_password(self, servico, usuario):
        raise KeyringError("sem cofre")

    def set_password(self, servico, usuario, senha):
        raise KeyringError("sem cofre")


class TestSegredos(unittest.TestCase):
    def setUp(self):
        self.original = keyring.get_keyring()
        self.cofre = CofreNaMemoria()
        keyring.set_keyring(self.cofre)

    def tearDown(self):
        keyring.set_keyring(self.original)

    def test_ida_e_volta(self):
        self.assertIsNone(segredos.obter())
        segredos.salvar("id", "segredo")
        self.assertEqual(segredos.obter(), ("id", "segredo"))
        segredos.apagar()
        self.assertIsNone(segredos.obter())
        segredos.apagar()  # apagar duas vezes não quebra

    def test_conteudo_corrompido(self):
        self.cofre.dados[(segredos.SERVICO, segredos.USUARIO)] = "não é json"
        self.assertIsNone(segredos.obter())

    def test_sem_cofre_no_sistema(self):
        keyring.set_keyring(CofreQuebrado())
        self.assertIsNone(segredos.obter())
        with self.assertRaises(segredos.ErroCofre):
            segredos.salvar("id", "s")


if __name__ == "__main__":
    unittest.main()
