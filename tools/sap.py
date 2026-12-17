# Part of Crucianelli SAP Connection Module
"""Cliente de solo lectura de SAP por HTTPS (servicios OData V4 y REST).

Solo arma la consulta HTTP y devuelve la respuesta. No decide nada sobre permisos: qué puede ver cada usuario
lo resuelve el módulo que consulta, a través del modelo sap.consulta.
"""
import re
from datetime import date

import requests

PARAM_URL = 'sap_conexion.url'
PARAM_MANDANTE = 'sap_conexion.mandante'
PARAM_USUARIO = 'sap_conexion.usuario'
PARAM_CLAVE = 'sap_conexion.clave'

TIMEOUT = 20  # segundos: la consulta la espera una persona en pantalla
_CAMPO = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_RUTA = re.compile(r'^/[A-Za-z0-9_\-./]*$')


class SapError(Exception):
    """SAP no configurado o inaccesible. El mensaje es apto para mostrar al usuario (no incluye credenciales)."""


def literal(valor):
    """Literal OData de un valor de Python: texto entre comillas simples (duplicando las propias) o fecha ISO."""
    if isinstance(valor, date):
        return valor.isoformat()
    return "'%s'" % str(valor).replace("'", "''")


def filtro(condiciones):
    """Expresión $filter a partir de [(campo, operador, valor)], unidas con `and`.

    @param condiciones operadores `eq`, `ge`, `le` o `contains` (el campo contiene el texto). El nombre del campo
           se valida; el valor se escapa.
    """
    partes = []
    for campo, operador, valor in condiciones:
        if not _CAMPO.match(campo) or operador not in ('eq', 'ge', 'le', 'contains'):
            raise ValueError(f'Condición no permitida: {campo} {operador}')
        if operador == 'contains':
            partes.append(f'contains({campo},{literal(str(valor))})')
        else:
            partes.append(f'{campo} {operador} {literal(valor)}')
    return ' and '.join(partes)


class SapCliente:

    def __init__(self, url, mandante, usuario, clave):
        self.url = (url or '').strip().rstrip('/')
        self.mandante = (mandante or '').strip()
        self.usuario = (usuario or '').strip()
        self.clave = clave or ''

    @classmethod
    def desde_ajustes(cls, env):
        get = env['ir.config_parameter'].sudo().get_param
        return cls(get(PARAM_URL), get(PARAM_MANDANTE), get(PARAM_USUARIO), get(PARAM_CLAVE))

    def leer(self, ruta, parametros=None):
        """GET a una ruta del servidor de SAP; devuelve el JSON de la respuesta.

        @param ruta ruta absoluta dentro del servidor (por ejemplo la de un servicio REST). La define el
               módulo que consulta, nunca el usuario.
        @param parametros parámetros de la consulta; el mandante se agrega solo.
        """
        if not (self.url and self.usuario and self.clave):
            raise SapError("Falta configurar la conexión con SAP en Ajustes generales.")
        if not self.url.lower().startswith('https://'):
            raise SapError("La dirección de SAP debe empezar con https://.")
        if not _RUTA.match(ruta) or '..' in ruta:
            raise ValueError(f'Ruta no permitida: {ruta}')
        parametros = dict(parametros or {})
        if self.mandante:
            parametros['sap-client'] = self.mandante
        try:
            # El certificado del servidor se verifica siempre (verify por defecto): no desactivarlo
            respuesta = requests.get(self.url + ruta, params=parametros,
                                     auth=(self.usuario, self.clave), headers={'Accept': 'application/json'},
                                     timeout=TIMEOUT, allow_redirects=False)
        except requests.exceptions.SSLError:
            raise SapError("No se pudo verificar el certificado del servidor de SAP.") from None
        except requests.exceptions.Timeout:
            raise SapError(f"SAP no respondió en {TIMEOUT} segundos.") from None
        except requests.exceptions.RequestException:
            raise SapError("No se pudo conectar con SAP.") from None
        if respuesta.status_code in (401, 403):
            raise SapError("SAP rechazó el usuario de conexión o le faltan permisos para esta consulta.")
        if respuesta.status_code == 404:
            raise SapError("SAP respondió con el código 404: el servicio no existe o no está publicado en ese "
                           "mandante.")
        if respuesta.status_code != 200:
            raise SapError(f"SAP respondió con el código {respuesta.status_code}.")
        try:
            return respuesta.json()
        except ValueError:
            raise SapError("La respuesta de SAP no tiene el formato esperado.") from None

    def odata(self, servicio, entidad, condiciones=(), campos=None, expandir=None, orden=None, limite=100):
        """Filas de una entidad de un servicio OData V4.

        @param servicio ruta del servicio, terminada en `/`.
        @param condiciones [(campo, operador, valor)] para el $filter.
        @param expandir asociaciones a traer con cada fila (por ejemplo ['_Posicion']).
        @return lista de diccionarios {campo: valor}.
        """
        if not _CAMPO.match(entidad):
            raise ValueError(f'Entidad no permitida: {entidad}')
        parametros = {'$top': str(int(limite))}
        if condiciones:
            parametros['$filter'] = filtro(condiciones)
        if campos:
            parametros['$select'] = ','.join(campos)
        if expandir:
            parametros['$expand'] = ','.join(expandir)
        if orden:
            parametros['$orderby'] = orden
        try:
            return self.leer(servicio.rstrip('/') + '/' + entidad, parametros)['value']
        except (KeyError, TypeError):
            raise SapError("La respuesta de SAP no tiene el formato esperado.") from None
