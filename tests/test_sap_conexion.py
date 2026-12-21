# Part of Crucianelli SAP Connection Module
from datetime import date, timedelta

import requests

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged

from ..tools import sap
from .common import Respuesta, configurar, simular

SERVICIO = '/sap/opu/odata4/sap/zprueba/srvd/sap/zprueba/0001/'


@tagged('post_install', '-at_install')
class TestSapConexion(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        configurar(cls.env)
        cls.Consulta = cls.env['sap.consulta']

    def test_01_consulta_odata(self):
        with simular([{'Documento': '1', 'Cliente': 'A'}]) as get:
            filas = self.Consulta._consultar_odata(
                'prueba', SERVICIO, 'Documento', [('Fecha', 'ge', date(2026, 1, 1))], clave=('Cliente', 'A'),
                campos=['Documento'], expandir=['_Posicion'], orden='Fecha desc', limite=5000)
        self.assertEqual(filas, [{'Documento': '1', 'Cliente': 'A'}])
        url, opciones = get.call_args.args[0], get.call_args.kwargs
        self.assertEqual(url, 'https://sap.example.com' + SERVICIO + 'Documento')
        self.assertEqual(opciones['params'], {
            '$top': '200', '$filter': "Fecha ge 2026-01-01 and Cliente eq 'A'", '$select': 'Documento',
            '$expand': '_Posicion', '$orderby': 'Fecha desc', 'sap-client': '110'})
        self.assertEqual(opciones['auth'], ('tecnico', 'secreto'))
        self.assertIs(opciones['allow_redirects'], False)
        self.assertNotIn('verify', opciones, 'el certificado de SAP se verifica siempre')

    def test_02_las_filas_con_otra_clave_se_descartan(self):
        filas_sap = [
            {'Documento': '1', 'Cliente': 'A', '_Posicion': [{'Cliente': 'A'}, {'Cliente': 'B'}, {}]},
            {'Documento': '2', 'Cliente': 'B'},
            {'Documento': '3'},
        ]
        with simular(filas_sap), self.assertLogs('odoo.addons.sap_conexion.models.sap_consulta', 'WARNING'):
            filas = self.Consulta._consultar_odata('prueba', SERVICIO, 'Documento', [], clave=('Cliente', 'A'))
        self.assertEqual(filas, [{'Documento': '1', 'Cliente': 'A', '_Posicion': [{'Cliente': 'A'}]}])
        with simular(filas_sap):
            self.assertEqual(len(self.Consulta._consultar_odata('prueba', SERVICIO, 'Documento', [])), 3,
                             'sin clave no se filtra: lo decide el módulo que consulta')

    def test_02b_la_clave_numerica_se_compara_sin_ceros_a_la_izquierda(self):
        """SAP puede devolver un número sin los ceros con los que lo guarda: es la misma clave."""
        filas_sap = [
            {'Documento': '53', 'Cliente': '30000111', '_Posicion': [
                {'Cliente': '30000111'}, {'Cliente': '0030000111'}, {'Cliente': '30000112'}]},
            {'Documento': '54', 'Cliente': '0030000111'},
            {'Documento': '55', 'Cliente': '300001110'},
            {'Documento': '56', 'Cliente': '30000111 '},
            {'Documento': '57', 'Cliente': 30000111},
        ]
        with simular(filas_sap) as get, self.assertLogs('odoo.addons.sap_conexion.models.sap_consulta', 'WARNING'):
            filas = self.Consulta._consultar_odata(
                'prueba', SERVICIO, 'Documento', [], clave=('Cliente', '0030000111'))
        self.assertEqual([fila['Documento'] for fila in filas], ['53', '54'])
        self.assertEqual(filas[0]['_Posicion'], [{'Cliente': '30000111'}, {'Cliente': '0030000111'}])
        self.assertEqual(get.call_args.kwargs['params']['$filter'], "Cliente eq '0030000111'",
                         'el filtro se manda como lo resolvió el módulo')
        # Una clave que no es un número se sigue comparando tal cual
        with simular([{'Cliente': 'A'}, {'Cliente': '0A'}, {'Cliente': 'a'}]), self.assertLogs(level='WARNING'):
            self.assertEqual(self.Consulta._consultar_odata('prueba', SERVICIO, 'Documento', [],
                                                            clave=('Cliente', 'A')), [{'Cliente': 'A'}])
        # Sin la clave en la fila no hay nada que comparar: se descarta
        with simular([{'Documento': '1'}, {'Documento': '2', 'Cliente': None}]), self.assertLogs(level='WARNING'):
            self.assertEqual(self.Consulta._consultar_odata('prueba', SERVICIO, 'Documento', [],
                                                            clave=('Cliente', '0')), [])

    def test_03_registro_de_consultas(self):
        usuario = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Interno', 'login': 'interno_sap', 'group_ids': [(6, 0, [self.env.ref('base.group_user').id])]})
        with simular([{'Cliente': 'A'}, {'Cliente': 'B'}]), self.assertLogs(level='WARNING'):
            self.Consulta.with_user(usuario)._consultar_odata('prueba', SERVICIO, 'Documento', [],
                                                              clave=('Cliente', 'A'))
        registro = self.Consulta.search([], limit=1)
        self.assertEqual(registro.create_uid, usuario)
        self.assertEqual((registro.origen, registro.entidad, registro.cantidad), ('prueba', 'Documento', 1))
        self.assertEqual(registro.criterio, "Cliente eq 'A'")
        with self.assertRaises(AccessError):
            self.Consulta.with_user(usuario).search([])
        # Un error no accede a datos: no se registra, y llega al usuario sin credenciales
        with simular(status_code=401), self.assertLogs(level='WARNING'), \
                self.assertRaisesRegex(UserError, 'rechazó el usuario'):
            self.Consulta._consultar_odata('prueba', SERVICIO, 'Documento', [])
        self.assertEqual(self.Consulta.search_count([]), 1)
        # Se conserva un año
        self.env.cr.execute("UPDATE sap_consulta SET create_date = %s WHERE id = %s",
                            (fields.Datetime.now() - timedelta(days=400), registro.id))
        self.Consulta.invalidate_model()
        self.Consulta._gc_registro()
        self.assertFalse(registro.exists())

    def test_04_valores_y_nombres_del_filtro(self):
        self.assertEqual(sap.literal("O'Higgins"), "'O''Higgins'")
        self.assertEqual(sap.filtro([('A', 'eq', "x' or '1' eq '1")]), "A eq 'x'' or ''1'' eq ''1'")
        self.assertEqual(sap.filtro([('A', 'contains', "12'3"), ('B', 'eq', 'x')]), "contains(A,'12''3') and B eq 'x'")
        for condicion in (("A eq '1' or B", 'eq', 'x'), ('A', 'ne', 'x'), ("A,'x') or contains(B", 'contains', 'x')):
            with self.assertRaises(ValueError):
                sap.filtro([condicion])
        cliente = sap.SapCliente.desde_ajustes(self.env)
        with simular([]) as get:
            for ruta in ('sap/x', '/sap/../x', '/sap/x?y=1', 'https://otro.example.com/x'):
                with self.assertRaises(ValueError):
                    cliente.leer(ruta)
            with self.assertRaises(ValueError):
                cliente.odata(SERVICIO, 'Documento?x')
        get.assert_not_called()

    def test_05_errores_sin_credenciales_en_el_mensaje(self):
        cliente = sap.SapCliente.desde_ajustes(self.env)
        casos = (
            (dict(status_code=401), 'rechazó el usuario'),
            (dict(status_code=404), 'no está publicado'),
            (dict(status_code=500), 'código 500'),
            (dict(contenido={'otra': 'cosa'}), 'formato esperado'),
            (dict(error=requests.exceptions.ConnectTimeout()), 'no respondió'),
            (dict(error=requests.exceptions.SSLError()), 'certificado'),
            (dict(error=requests.exceptions.ConnectionError('tecnico:secreto@sap')), 'No se pudo conectar'),
        )
        for respuesta, mensaje in casos:
            with simular(**respuesta), self.assertRaisesRegex(sap.SapError, mensaje) as error:
                cliente.odata(SERVICIO, 'Documento')
            self.assertNotIn('secreto', str(error.exception))
        with simular() as get:
            get.return_value = Respuesta(None)
            with self.assertRaisesRegex(sap.SapError, 'formato esperado'):
                cliente.leer('/sap/bc/zprueba')
            with self.assertRaisesRegex(sap.SapError, 'https'):
                sap.SapCliente('http://sap.example.com', '110', 'tecnico', 'secreto').leer('/sap/bc/zprueba')
            with self.assertRaisesRegex(sap.SapError, 'Falta configurar'):
                sap.SapCliente('', '', '', '').leer('/sap/bc/zprueba')

    def test_06_consulta_rest(self):
        with simular(contenido={'stories': []}) as get:
            respuesta = self.Consulta._consultar_rest('prueba', '/sap/bc/zprueba/v2/datos', {'kunag': '30000111'})
        self.assertEqual(respuesta, {'stories': []})
        self.assertEqual(get.call_args.args[0], 'https://sap.example.com/sap/bc/zprueba/v2/datos')
        self.assertEqual(get.call_args.kwargs['params'], {'kunag': '30000111', 'sap-client': '110'})
        registro = self.Consulta.search([], limit=1)
        self.assertEqual((registro.origen, registro.entidad, registro.criterio),
                         ('prueba', '/sap/bc/zprueba/v2/datos', "kunag eq '30000111'"))

    def test_07_probar_conexion_desde_ajustes(self):
        ajustes = self.env['res.config.settings'].create({
            'sap_url': 'https://sap.example.com', 'sap_usuario': 'tecnico', 'sap_clave': 'secreto'})
        # Las pruebas las agregan los módulos instalados: acá se fijan para no depender de cuáles haya
        pruebas = []
        self.patch(type(self.Consulta), '_pruebas_de_conexion', lambda self: pruebas)
        with simular([]):
            self.assertEqual(ajustes.action_sap_probar()['params']['type'], 'warning',
                             'sin módulos que consulten no hay con qué probar')
        pruebas.append(('Servicio de prueba', SERVICIO, 'Documento'))
        with simular([]) as get:
            self.assertEqual(ajustes.action_sap_probar()['params']['type'], 'success')
        self.assertEqual(get.call_args.kwargs['params'], {'$top': '1', 'sap-client': '110'})
        with simular(status_code=403):
            resultado = ajustes.action_sap_probar()['params']
        self.assertEqual(resultado['type'], 'danger')
        self.assertIn('Servicio de prueba', resultado['message'])
        self.assertFalse(self.Consulta.search([]), 'probar la conexión no lee datos: no se registra')
