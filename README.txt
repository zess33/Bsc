Mega Escalaciones CCN (Flask)
============================

Requisitos previos
------------------
* Python 3.11+
* pip

Configuración inicial
---------------------
1. Crea un entorno virtual y actívalo.
2. Instala dependencias: `pip install -r requirements.txt`.
3. Copia `.env.example` a `.env` y ajusta variables (SECRET_KEY, DB_PATH, ADMIN_EMAIL, ADMIN_PASSWORD, APP_PORT).
4. (Opcional) Coloca un archivo `sucursales.csv` en la raíz con el formato de `sucursales_template.csv` para precargar sucursales.

Ejecución
---------
1. Ejecuta `python app.py`.
2. La aplicación arranca en `http://127.0.0.1:5001` por defecto.
3. Ingresa con el usuario administrador definido en `.env` (se genera automáticamente si la tabla está vacía).

Notas
-----
* El modo debug se activa automáticamente en desarrollo.
* Para producción usa un servidor WSGI (ej. gunicorn) y desactiva debug.
* Todos los archivos CSV se exportan en UTF-8 con BOM.
