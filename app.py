
from flask import Flask, render_template, request, redirect, url_for, session
from functools import wraps
from werkzeug.security import check_password_hash, generate_password_hash
from decimal import Decimal
import os
import psycopg
from psycopg.errors import UniqueViolation
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_USER = os.getenv("ADMIN_USER")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or "clave-temporal-dulce-colombia"


# CONEXIÓN CON SUPABASE
def conectar_db():
    return psycopg.connect(DATABASE_URL)


# PROTEGER LAS RUTAS DEL ADMINISTRADOR
def administrador_requerido(funcion):
    @wraps(funcion)
    def decorada(*args, **kwargs):
        if not session.get('administrador'):
            return redirect(url_for('login'))
        return funcion(*args, **kwargs)
    return decorada


# PÁGINA DE INICIO
@app.route('/')
def inicio():
    return render_template('index.html')


# INICIAR SESIÓN DEL ADMINISTRADOR
@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('administrador'):
        return redirect(url_for('panel_admin'))

    error = None

    if request.method == 'POST':
        usuario = request.form.get('usuario', '')
        contrasena = request.form.get('contrasena', '')

        if not ADMIN_USER or not ADMIN_PASSWORD:
            error = "Faltan las credenciales del administrador en el archivo .env"
        elif usuario == ADMIN_USER and contrasena == ADMIN_PASSWORD:
            session['administrador'] = True
            return redirect(url_for('panel_admin'))
        else:
            error = "Usuario o contraseña incorrectos."

    return render_template('login.html', error=error)


# CERRAR SESIÓN DEL ADMINISTRADOR
@app.route('/logout', methods=['POST'])
@administrador_requerido
def logout():
    session.pop('administrador', None)
    return redirect(url_for('inicio'))


# REGISTRO DE CLIENTES
@app.route('/registro', methods=['GET', 'POST'])
def registro():
    error = None

    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        correo = request.form.get('correo', '').strip().lower()
        contrasena = request.form.get('contrasena', '')

        if not nombre or not correo or not contrasena:
            error = "Todos los campos son obligatorios."
        elif len(contrasena) < 8:
            error = "La contraseña debe tener mínimo 8 caracteres."
        else:
            contrasena_segura = generate_password_hash(contrasena)
            conexion = conectar_db()
            cursor = conexion.cursor()

            try:
                cursor.execute(
                    """INSERT INTO clientes
                    (nombre, correo, contrasena)
                    VALUES (%s, %s, %s)
                    RETURNING id, nombre""",
                    (nombre, correo, contrasena_segura)
                )

                cliente = cursor.fetchone()
                conexion.commit()

                session['cliente_id'] = cliente[0]
                session['cliente_nombre'] = cliente[1]
                return redirect(url_for('listar_productos'))

            except UniqueViolation:
                conexion.rollback()
                error = "Ese correo electrónico ya está registrado."
            finally:
                cursor.close()
                conexion.close()

    return render_template('registro.html', error=error)


# INICIO DE SESIÓN DE CLIENTES
@app.route('/login_cliente', methods=['GET', 'POST'])
def login_cliente():
    error = None

    if request.method == 'POST':
        correo = request.form.get('correo', '').strip().lower()
        contrasena = request.form.get('contrasena', '')

        conexion = conectar_db()
        cursor = conexion.cursor()

        try:
            cursor.execute(
                """SELECT id, nombre, contrasena
                FROM clientes
                WHERE correo = %s""",
                (correo,)
            )
            cliente = cursor.fetchone()
        finally:
            cursor.close()
            conexion.close()

        if cliente and check_password_hash(cliente[2], contrasena):
            session['cliente_id'] = cliente[0]
            session['cliente_nombre'] = cliente[1]
            return redirect(url_for('listar_productos'))

        error = "Correo o contraseña incorrectos."

    return render_template('login_cliente.html', error=error)


# CERRAR SESIÓN DEL CLIENTE
@app.route('/logout_cliente', methods=['POST'])
def logout_cliente():
    session.pop('cliente_id', None)
    session.pop('cliente_nombre', None)
    return redirect(url_for('inicio'))


# PANEL PRIVADO DEL ADMINISTRADOR
@app.route('/admin')
@administrador_requerido
def panel_admin():
    conexion = conectar_db()
    cursor = conexion.cursor()

    try:
        cursor.execute("SELECT * FROM productos ORDER BY id")
        productos = cursor.fetchall()
    finally:
        cursor.close()
        conexion.close()

    return render_template('admin.html', productos=productos)


# CREATE: AGREGAR PRODUCTOS
@app.route('/agregar', methods=['GET', 'POST'])
@administrador_requerido
def agregar_producto():
    if request.method == 'POST':
        nombre = request.form['nombre']
        descripcion = request.form['descripcion']
        precio = request.form['precio']
        cantidad = request.form['cantidad']

        conexion = conectar_db()
        cursor = conexion.cursor()

        try:
            cursor.execute(
                """INSERT INTO productos
                (nombre, descripcion, precio, cantidad)
                VALUES (%s, %s, %s, %s)""",
                (nombre, descripcion, precio, cantidad)
            )
            conexion.commit()
        finally:
            cursor.close()
            conexion.close()

        return redirect(url_for('panel_admin'))

    return render_template('agregar.html')


# READ: MOSTRAR PRODUCTOS A LOS CLIENTES
@app.route('/productos')
def listar_productos():
    conexion = conectar_db()
    cursor = conexion.cursor()

    try:
        cursor.execute("SELECT * FROM productos ORDER BY id")
        productos = cursor.fetchall()
    finally:
        cursor.close()
        conexion.close()

    return render_template('productos.html', productos=productos)


# AGREGAR PRODUCTOS AL CARRITO
@app.route('/agregar_carrito/<int:id>', methods=['POST'])
def agregar_carrito(id):
    conexion = conectar_db()
    cursor = conexion.cursor()

    try:
        cursor.execute(
            "SELECT cantidad FROM productos WHERE id = %s",
            (id,)
        )
        producto = cursor.fetchone()

        carrito = session.get('carrito', {})
        producto_id = str(id)
        cantidad_actual = carrito.get(producto_id, 0)

        if producto is not None and cantidad_actual < producto[0]:
            carrito[producto_id] = cantidad_actual + 1
            session['carrito'] = carrito
    finally:
        cursor.close()
        conexion.close()

    return redirect(url_for('listar_productos'))


# VER EL CARRITO DE COMPRAS
@app.route('/carrito')
def ver_carrito():
    carrito = session.get('carrito', {})
    productos_carrito = []
    total = 0

    conexion = conectar_db()
    cursor = conexion.cursor()

    try:
        for producto_id, cantidad in carrito.items():
            cursor.execute(
                "SELECT * FROM productos WHERE id = %s",
                (int(producto_id),)
            )
            producto = cursor.fetchone()

            if producto is not None and cantidad > 0:
                cantidad_disponible = producto[4]
                cantidad_carrito = min(cantidad, cantidad_disponible)

                if cantidad_carrito <= 0:
                    continue

                subtotal = float(producto[3]) * cantidad_carrito

                productos_carrito.append({
                    'id': producto[0],
                    'nombre': producto[1],
                    'descripcion': producto[2],
                    'precio': float(producto[3]),
                    'cantidad': cantidad_carrito,
                    'subtotal': subtotal
                })

                total += subtotal
                carrito[producto_id] = cantidad_carrito
            else:
                carrito.pop(producto_id, None)

        session['carrito'] = carrito
    finally:
        cursor.close()
        conexion.close()

    return render_template(
        'carrito.html',
        productos=productos_carrito,
        total=total
    )


# AUMENTAR O DISMINUIR CANTIDADES DEL CARRITO
@app.route('/actualizar_carrito/<int:id>', methods=['POST'])
def actualizar_carrito(id):
    carrito = session.get('carrito', {})
    producto_id = str(id)
    accion = request.form.get('accion')

    if producto_id in carrito:
        if accion == 'aumentar':
            conexion = conectar_db()
            cursor = conexion.cursor()

            try:
                cursor.execute(
                    "SELECT cantidad FROM productos WHERE id = %s",
                    (id,)
                )
                producto = cursor.fetchone()

                if producto is not None and carrito[producto_id] < producto[0]:
                    carrito[producto_id] += 1
            finally:
                cursor.close()
                conexion.close()

        elif accion == 'disminuir':
            carrito[producto_id] -= 1

            if carrito[producto_id] <= 0:
                carrito.pop(producto_id)

        session['carrito'] = carrito

    return redirect(url_for('ver_carrito'))


# ELIMINAR PRODUCTO DEL CARRITO
@app.route('/eliminar_carrito/<int:id>', methods=['POST'])
def eliminar_del_carrito(id):
    carrito = session.get('carrito', {})
    producto_id = str(id)

    carrito.pop(producto_id, None)
    session['carrito'] = carrito

    return redirect(url_for('ver_carrito'))


# FINALIZAR COMPRA
@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    carrito = session.get('carrito', {})

    if not carrito:
        return redirect(url_for('ver_carrito'))

    conexion = conectar_db()
    cursor = conexion.cursor()

    nombre = ''
    correo = ''
    cliente_id = session.get('cliente_id')

    try:
        if cliente_id:
            cursor.execute(
                "SELECT nombre, correo FROM clientes WHERE id = %s",
                (cliente_id,)
            )
            cliente = cursor.fetchone()

            if cliente is None:
                session.pop('cliente_id', None)
                session.pop('cliente_nombre', None)
                cliente_id = None
            else:
                nombre, correo = cliente[0], cliente[1]

        if request.method == 'POST':
            if not cliente_id:
                nombre = request.form.get('nombre', '').strip()
                correo = request.form.get('correo', '').strip().lower()

            if not nombre or not correo:
                return render_template(
                    'checkout.html',
                    productos=[],
                    total=Decimal('0'),
                    nombre=nombre,
                    correo=correo,
                    error="Debes completar tu nombre y correo."
                )

            productos_pedido = []
            total = Decimal('0')

            for producto_id, cantidad in carrito.items():
                cantidad = int(cantidad)

                cursor.execute(
                    """SELECT id, nombre, precio, cantidad
                    FROM productos
                    WHERE id = %s
                    FOR UPDATE""",
                    (int(producto_id),)
                )
                producto = cursor.fetchone()

                if producto is None:
                    raise ValueError(
                        "Uno de los productos del carrito ya no está disponible."
                    )

                if cantidad <= 0 or producto[3] < cantidad:
                    raise ValueError(
                        f"No hay suficientes unidades de {producto[1]}."
                    )

                precio = producto[2]
                subtotal = precio * cantidad
                total += subtotal

                productos_pedido.append({
                    'id': producto[0],
                    'nombre': producto[1],
                    'precio': precio,
                    'cantidad': cantidad,
                    'subtotal': subtotal
                })

            cursor.execute(
                """INSERT INTO pedidos
                (cliente_id, nombre_cliente, correo_cliente, total)
                VALUES (%s, %s, %s, %s)
                RETURNING id""",
                (cliente_id, nombre, correo, total)
            )
            pedido_id = cursor.fetchone()[0]

            for producto in productos_pedido:
                cursor.execute(
                    """INSERT INTO detalle_pedidos
                    (pedido_id, producto_id, nombre_producto,
                     precio, cantidad, subtotal)
                    VALUES (%s, %s, %s, %s, %s, %s)""",
                    (
                        pedido_id,
                        producto['id'],
                        producto['nombre'],
                        producto['precio'],
                        producto['cantidad'],
                        producto['subtotal']
                    )
                )

                cursor.execute(
                    """UPDATE productos
                    SET cantidad = cantidad - %s
                    WHERE id = %s""",
                    (producto['cantidad'], producto['id'])
                )

            conexion.commit()
            session.pop('carrito', None)

            return render_template(
                'checkout.html',
                productos=[],
                total=total,
                nombre=nombre,
                correo=correo,
                confirmado=True,
                pedido_id=pedido_id
            )

        productos = []
        total = Decimal('0')

        for producto_id, cantidad in carrito.items():
            cursor.execute(
                """SELECT id, nombre, descripcion, precio
                FROM productos
                WHERE id = %s""",
                (int(producto_id),)
            )
            producto = cursor.fetchone()

            if producto is not None:
                cantidad = int(cantidad)
                subtotal = producto[3] * cantidad
                total += subtotal

                productos.append({
                    'id': producto[0],
                    'nombre': producto[1],
                    'descripcion': producto[2],
                    'precio': producto[3],
                    'cantidad': cantidad,
                    'subtotal': subtotal
                })

        return render_template(
            'checkout.html',
            productos=productos,
            total=total,
            nombre=nombre,
            correo=correo
        )

    except ValueError as error:
        conexion.rollback()

        productos = []
        total = Decimal('0')

        for producto_id, cantidad in carrito.items():
            cursor.execute(
                """SELECT id, nombre, descripcion, precio
                FROM productos
                WHERE id = %s""",
                (int(producto_id),)
            )
            producto = cursor.fetchone()

            if producto is not None:
                cantidad = int(cantidad)
                subtotal = producto[3] * cantidad
                total += subtotal

                productos.append({
                    'id': producto[0],
                    'nombre': producto[1],
                    'descripcion': producto[2],
                    'precio': producto[3],
                    'cantidad': cantidad,
                    'subtotal': subtotal
                })

        return render_template(
            'checkout.html',
            productos=productos,
            total=total,
            nombre=nombre,
            correo=correo,
            error=str(error)
        )

    except Exception:
        conexion.rollback()
        raise

    finally:
        cursor.close()
        conexion.close()


# VER EL HISTORIAL DE PEDIDOS DEL CLIENTE CON SUS PRODUCTOS
@app.route('/mis_pedidos')
def mis_pedidos():
    if not session.get('cliente_id'):
        return redirect(url_for('login_cliente'))

    conexion = conectar_db()
    cursor = conexion.cursor()

    try:
        cursor.execute(
            """SELECT id, total, fecha_pedido, estado
            FROM pedidos
            WHERE cliente_id = %s
            ORDER BY fecha_pedido DESC""",
            (session['cliente_id'],)
        )

        pedidos_db = cursor.fetchall()
        pedidos = []

        for pedido in pedidos_db:
            cursor.execute(
                """SELECT nombre_producto, precio, cantidad, subtotal
                FROM detalle_pedidos
                WHERE pedido_id = %s
                ORDER BY id""",
                (pedido[0],)
            )

            detalles = cursor.fetchall()

            pedidos.append({
                'id': pedido[0],
                'total': pedido[1],
                'fecha': pedido[2],
                'estado': pedido[3],
                'productos': detalles
            })

    finally:
        cursor.close()
        conexion.close()

    return render_template('mis_pedidos.html', pedidos=pedidos)


# UPDATE: EDITAR PRODUCTOS
@app.route('/editar/<int:id>', methods=['GET', 'POST'])
@administrador_requerido
def editar_producto(id):
    conexion = conectar_db()
    cursor = conexion.cursor()

    try:
        if request.method == 'POST':
            nombre = request.form['nombre']
            descripcion = request.form['descripcion']
            precio = request.form['precio']
            cantidad = request.form['cantidad']

            cursor.execute(
                """UPDATE productos
                SET nombre = %s, descripcion = %s,
                    precio = %s, cantidad = %s
                WHERE id = %s""",
                (nombre, descripcion, precio, cantidad, id)
            )
            conexion.commit()
            return redirect(url_for('panel_admin'))

        cursor.execute(
            "SELECT * FROM productos WHERE id = %s",
            (id,)
        )
        producto = cursor.fetchone()
    finally:
        cursor.close()
        conexion.close()

    if producto is None:
        return "Producto no encontrado", 404

    return render_template('editar.html', producto=producto)


# DELETE: ELIMINAR PRODUCTOS DEL CATÁLOGO
@app.route('/eliminar/<int:id>', methods=['POST'])
@administrador_requerido
def eliminar_producto(id):
    conexion = conectar_db()
    cursor = conexion.cursor()

    try:
        cursor.execute(
            "DELETE FROM productos WHERE id = %s",
            (id,)
        )
        conexion.commit()
    finally:
        cursor.close()
        conexion.close()

    return redirect(url_for('panel_admin'))


# EJECUTAR APLICACIÓN
if __name__ == '__main__':
    app.run(debug=True)
