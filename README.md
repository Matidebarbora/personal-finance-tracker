# Wallet

Control de finanzas personales que corre en tu propio computador: ingresos y gastos por mes en una cuenta corriente y dos tarjetas de crédito, sobre una base SQLite local. Tiene una versión web (la principal) y una de terminal (TUI).

## Qué hace

- Períodos según el estado de cuenta de la tarjeta (cierra el día 24).
- Árbol de cuentas, grupos e ítems que se pueden crear, renombrar, quitar y colapsar.
- Movimientos con estado pagado/pendiente, marca de revisado, nota y cuotas.
- **Real esperado:** cuánto quedará al cierre del período contando lo pendiente.
- **Gasto esperado** por grupo, que se mantiene de un mes al siguiente, con barra de avance. En lo comprometido, cada grupo cuenta lo mayor entre su gasto esperado y lo ingresado.
- Búsqueda por monto o texto, destildar y borrar por grupo.
- Dashboard con gráficos y desglose completo del mes al hacer clic en los totales.
- Cada mes nuevo parte vacío: solo llegan el saldo del mes anterior y las cuotas pendientes.
- Temas claro y oscuro.

## Instalación

Necesitas Python 3.12 y Node.js.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
(cd web/frontend && npm install && npm run build)
```

## Uso

```bash
.venv/bin/python web/server.py
```

y abre http://127.0.0.1:8765. La versión de terminal se abre con `.venv/bin/python app.py`.

En macOS, `scripts/make_app.sh` crea `~/Applications/Wallet.app` para abrirla con doble clic.

Las cuentas (Cuenta Corriente, TC Nacional, TC Internacional) y el día de cierre están definidos en `core.py`.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

## Privacidad

Tus datos quedan en `finances.db`, que está excluido del repositorio. El servidor solo escucha en `127.0.0.1`. No tiene usuarios ni contraseñas: es para uso local, no la expongas a una red.
