# Part of Crucianelli SAP Connection Module
{
    'name': 'Conexión con SAP',
    'version': '19.0.1.0.0',
    'category': 'Technical',
    'summary': 'Conexión de solo lectura con SAP para los módulos de Crucianelli',
    'description': """
Conexión con SAP
================
Base común para los módulos que leen datos de SAP:
- Una sola configuración (servidor, mandante y usuario técnico) en Ajustes generales
- Cliente HTTP de solo lectura para servicios OData V4 y REST
- Verificación de cada fila contra la clave por la que se filtró
- Registro de las consultas (quién, qué y cuántas filas)

No consulta nada por sí solo: cada módulo define sus consultas y sus reglas de acceso.
    """,
    'author': 'Crucianelli',
    'website': 'https://www.crucianelli.com',
    'license': 'LGPL-3',
    'depends': ['base_setup'],
    'data': [
        'security/sap_security.xml',
        'security/ir.model.access.csv',
        'views/res_config_settings_views.xml',
        'views/sap_consulta_views.xml',
    ],
    'installable': True,
    'application': False,
}
