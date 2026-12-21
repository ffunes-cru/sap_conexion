# Conexión con SAP (`sap_conexion`)

Base común de Odoo 19 para los módulos de Crucianelli que **leen** datos de SAP. No consulta nada por sí solo:
cada módulo define sus consultas y sus reglas de acceso, y este módulo pone lo que es igual para todos.

## Qué trae

- **Una sola configuración** en *Ajustes → Ajustes generales → Conexión con SAP*: servidor (`https://`),
  mandante, usuario técnico y contraseña. **Probar conexión** llama a cada servicio que usan los módulos
  instalados.
- **Cliente de solo lectura** (`tools/sap.py`, clase `SapCliente`): solo `GET`, solo `https`, certificado
  verificado siempre, sin redirecciones, 20 segundos de espera y errores sin credenciales en el mensaje.
  Sirve para servicios OData V4 (`odata`) y REST (`leer`).
- **Punto único de consulta** (modelo `sap.consulta`): agrega al filtro la clave por la que el usuario puede
  ver, limita a 200 filas, verifica cada fila (y las expandidas) contra esa clave y registra la consulta.
- **Registro** en *Ajustes → Técnico → Consultas a SAP*: quién, qué módulo, qué criterio y cuántas filas. Se
  conserva un año. Las consultas que fallan quedan en el log del servidor.

## Cómo lo usa un módulo

```python
from odoo import api, models

SERVICIO = '/sap/opu/odata4/sap/zapi_ejemplo_o4/srvd/sap/zsd_ejemplo/0001/'


class EjemploSap(models.AbstractModel):
    _name = 'ejemplo.sap'
    _description = 'Consultas de Ejemplo a SAP'

    @api.model
    def _buscar_documentos(self, desde, hasta):
        codigo = self._codigo_del_usuario()   # sale del usuario, nunca de un parámetro del navegador
        return self.env['sap.consulta']._consultar_odata(
            'ejemplo', SERVICIO, 'Documento',
            [('Fecha', 'ge', desde), ('Fecha', 'le', hasta)],
            clave=('Cliente', codigo))


class SapConsulta(models.Model):
    _inherit = 'sap.consulta'

    @api.model
    def _pruebas_de_conexion(self):
        return super()._pruebas_de_conexion() + [('Ejemplo', SERVICIO, 'Documento')]
```

Reglas para quien agrega consultas:

1. La **clave** (código de cliente, de proveedor, sociedad…) la resuelve el módulo a partir del usuario. Este
   módulo no sabe quién puede ver qué: no guarda códigos de cliente ni los relaciona con usuarios.
2. Los métodos que consultan empiezan con **guion bajo**, para que no se puedan llamar por RPC.
3. La ruta del servicio es una constante del módulo, nunca un dato del usuario.
4. La verificación de filas compara los **números sin los ceros a la izquierda**: SAP guarda `0030000111` y un
   servicio OData puede devolver `30000111`. El módulo pasa la clave como la guarda SAP, con los ceros.
5. En un servicio **REST** (`_consultar_rest`) no hay verificación genérica de filas: el módulo tiene que
   comprobar que la respuesta corresponde a lo que el usuario puede ver.
6. Para ver su parte del registro, el módulo da a su grupo lectura sobre `sap.consulta` con una regla limitada
   a su `origen`.

## Tests

`tests/common.py` trae `configurar(env)` y `simular(filas)` para probar sin SAP, también desde otros módulos:

```python
from odoo.addons.sap_conexion.tests.common import configurar, simular
```

## Seguridad

La contraseña del usuario técnico queda en los parámetros del sistema de Odoo: la puede leer quien administre
la base. El usuario de SAP tiene que ser de solo lectura y con los permisos mínimos de cada servicio.
