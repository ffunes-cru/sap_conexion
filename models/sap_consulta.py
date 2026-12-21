# Part of Crucianelli SAP Connection Module
import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..tools import sap

_logger = logging.getLogger(__name__)

MAX_FILAS = 200
DIAS_DE_REGISTRO = 365


class SapConsulta(models.Model):
    """Registro de las consultas a SAP y punto único por el que pasan.

    Cada módulo que lee de SAP llama a `_consultar_odata` (o `_consultar_rest`) desde sus propios métodos, que
    son los que resuelven por qué clave puede filtrar el usuario. Acá se agrega esa clave al filtro, se limita
    la cantidad de filas, se verifica cada fila contra la clave y se registra la consulta. Las que fallan
    quedan en el log del servidor.

    Los métodos empiezan con guion bajo a propósito: no se pueden llamar por RPC.
    """
    _name = 'sap.consulta'
    _description = 'Consulta a SAP'
    _order = 'create_date desc, id desc'

    origen = fields.Char(string='Módulo', readonly=True, index=True)
    entidad = fields.Char(string='Consulta', readonly=True)
    criterio = fields.Char(string='Criterio', readonly=True)
    cantidad = fields.Integer(string='Filas', readonly=True)

    @api.model
    def _consultar_odata(self, origen, servicio, entidad, condiciones, clave=None, registro=None, **opciones):
        """Consulta una entidad OData con el filtro de la clave ya puesto y deja el registro.

        @param origen nombre técnico del módulo que consulta.
        @param clave (campo, valor) por el que se restringe la consulta, o None si el usuario puede ver todo.
               El valor lo resuelve el módulo a partir del usuario, nunca de un parámetro del navegador.
        @param registro valores adicionales para el registro de la consulta.
        @return las filas cuya clave coincide (todas, si no hay clave).
        """
        condiciones = list(condiciones)
        if clave:
            condiciones.append((clave[0], 'eq', clave[1]))
        opciones['limite'] = min(opciones.get('limite') or MAX_FILAS, MAX_FILAS)
        try:
            filas = sap.SapCliente.desde_ajustes(self.env).odata(servicio, entidad, condiciones, **opciones)
        except sap.SapError as error:
            # No se guarda en la tabla (el error deshace la transacción) y no hubo acceso a datos: va al log
            _logger.warning('Consulta a SAP fallida (%s %s, usuario %s): %s', origen, entidad, self.env.uid, error)
            raise UserError(str(error)) from None
        if clave:
            filas = self._solo_de_la_clave(filas, clave[0], clave[1], entidad)
        self.sudo().create(dict(registro or {}, origen=origen, entidad=entidad,
                                criterio=sap.filtro(condiciones)[:250], cantidad=len(filas)))
        return filas

    @api.model
    def _clave_comparable(self, valor):
        """Valor de una clave listo para comparar: un número, sin los ceros a la izquierda.

        SAP guarda los números de cliente y de documento con ceros a la izquierda, pero un servicio OData los
        puede devolver sin ellos (rutina de conversión ALPHA del campo). Los dos son el mismo número.
        @return el valor sin ceros a la izquierda si es un texto de solo dígitos; si no, el valor tal cual.
        """
        if isinstance(valor, str) and valor.isdigit():
            return valor.lstrip('0') or '0'
        return valor

    @api.model
    def _solo_de_la_clave(self, filas, campo, valor, entidad):
        """Descarta (y avisa en el log) toda fila, propia o expandida, cuya clave no sea la pedida.

        Un número se compara sin los ceros a la izquierda (ver _clave_comparable).
        """
        pedido = self._clave_comparable(valor)

        def es_de_la_clave(fila):
            return campo in fila and self._clave_comparable(fila[campo]) == pedido

        propias = []
        for fila in filas:
            if not es_de_la_clave(fila):
                _logger.warning('SAP devolvió en %s una fila con otro valor de %s; se descarta.', entidad, campo)
                continue
            for asociacion, hijas in fila.items():
                if isinstance(hijas, list):
                    fila[asociacion] = [hija for hija in hijas if es_de_la_clave(hija)]
                    if len(fila[asociacion]) != len(hijas):
                        _logger.warning('SAP devolvió en %s.%s filas con otro valor de %s; se descartan.',
                                        entidad, asociacion, campo)
            propias.append(fila)
        return propias

    @api.model
    def _consultar_rest(self, origen, ruta, parametros, registro=None):
        """Consulta un servicio REST de SAP y deja el registro.

        No hay verificación genérica de filas: el formato de la respuesta es propio de cada servicio, así que
        el módulo que consulta tiene que verificar que lo devuelto corresponde a lo que el usuario puede ver.
        @return el JSON de la respuesta.
        """
        try:
            respuesta = sap.SapCliente.desde_ajustes(self.env).leer(ruta, parametros)
        except sap.SapError as error:
            _logger.warning('Consulta a SAP fallida (%s %s, usuario %s): %s', origen, ruta, self.env.uid, error)
            raise UserError(str(error)) from None
        criterio = ' and '.join(f'{campo} eq {sap.literal(valor)}' for campo, valor in sorted(parametros.items()))
        self.sudo().create(dict(registro or {}, origen=origen, entidad=ruta, criterio=criterio[:250],
                                cantidad=len(respuesta) if isinstance(respuesta, list) else 1))
        return respuesta

    @api.model
    def _pruebas_de_conexion(self):
        """Servicios con los que se prueba la conexión desde Ajustes: [(nombre, servicio OData, entidad)].

        Cada módulo agrega los suyos con super().
        """
        return []

    @api.autovacuum
    def _gc_registro(self):
        """Borra el registro de consultas de más de un año."""
        limite = fields.Datetime.now() - timedelta(days=DIAS_DE_REGISTRO)
        self.sudo().search([('create_date', '<', limite)]).unlink()
