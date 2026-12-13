import json
import pytest


class Resp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class SesionFalsa:
    """Sesión HTTP falsa: devuelve respuestas en orden y cuenta llamadas."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    def get(self, url, params=None, timeout=None):
        self.llamadas.append((url, params))
        status, data = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        return Resp(status, data)


@pytest.fixture
def sesion_falsa():
    return SesionFalsa
