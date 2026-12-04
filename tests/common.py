# Part of Crucianelli SAP Connection Module
"""Simulación de SAP para los tests de este módulo y de los que consultan a través de él."""
from unittest.mock import patch

from ..tools import sap


class Respuesta:
    def __init__(self, contenido, status_code=200):
        self.status_code = status_code
        self._contenido = contenido

    def json(self):
        if self._contenido is None:
            raise ValueError('sin JSON')
        return self._contenido


def configurar(env, url='https://sap.example.com/', mandante='110', usuario='tecnico', clave='secreto'):
    """Carga una conexión de prueba en los parámetros del sistema."""
    parametros = env['ir.config_parameter'].sudo()
    for parametro, valor in ((sap.PARAM_URL, url), (sap.PARAM_MANDANTE, mandante),
                             (sap.PARAM_USUARIO, usuario), (sap.PARAM_CLAVE, clave)):
        parametros.set_param(parametro, valor)


def simular(filas=(), status_code=200, error=None, contenido=None):
    """Reemplaza la llamada HTTP; el mock guarda la URL y los parámetros de cada llamada.

    @param filas filas de una respuesta OData. Con `contenido` se devuelve ese JSON tal cual (servicios REST).
    """
    contenido = contenido if contenido is not None else {'value': list(filas)}
    return patch.object(sap.requests, 'get', side_effect=error, return_value=Respuesta(contenido, status_code))
