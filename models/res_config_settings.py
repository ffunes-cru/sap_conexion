# Part of Crucianelli SAP Connection Module
from odoo import fields, models, _

from ..tools import sap


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sap_url = fields.Char(
        string='Dirección de SAP', config_parameter=sap.PARAM_URL,
        help='Dirección https del servidor, sin la ruta del servicio. Por ejemplo https://sap.ejemplo.com')
    sap_mandante = fields.Char(string='Mandante', config_parameter=sap.PARAM_MANDANTE)
    sap_usuario = fields.Char(string='Usuario de conexión', config_parameter=sap.PARAM_USUARIO)
    sap_clave = fields.Char(string='Contraseña', config_parameter=sap.PARAM_CLAVE)

    def action_sap_probar(self):
        """Prueba la conexión con los valores del formulario, antes de guardarlos, contra cada servicio instalado."""
        self.ensure_one()
        cliente = sap.SapCliente(self.sap_url, self.sap_mandante, self.sap_usuario, self.sap_clave)
        pruebas = self.env['sap.consulta']._pruebas_de_conexion()
        correctos, errores = [], []
        for nombre, servicio, entidad in pruebas:
            try:
                cliente.odata(servicio, entidad, limite=1)
                correctos.append(nombre)
            except sap.SapError as e:
                errores.append(f'{nombre}: {e}')
        if errores:
            tipo, mensaje = 'danger', ' '.join(errores)
        elif correctos:
            tipo, mensaje = 'success', _("Conexión correcta. Respondieron: %s.", ', '.join(correctos))
        else:
            tipo, mensaje = 'warning', _("No hay ningún módulo instalado que consulte a SAP: no hay con qué probar.")
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': _("SAP"), 'message': mensaje, 'type': tipo, 'sticky': tipo == 'danger'},
        }
