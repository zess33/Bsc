import csv
import io
import os
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv
from flask import (Flask, Response, abort, flash, redirect, render_template,
                   request, url_for)
from flask_login import (LoginManager, UserMixin, current_user, login_required,
                         login_user, logout_user)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'change-me')
db_path = os.getenv('DB_PATH', 'mega_form.db')
if not os.path.isabs(db_path):
    db_path = str(BASE_DIR / db_path)
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

login_manager = LoginManager(app)
login_manager.login_view = 'login'

db = SQLAlchemy(app)


class Agente(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    nombre = db.Column(db.String(255), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    is_supervisor = db.Column(db.Boolean, default=False)
    is_super_lectura = db.Column(db.Boolean, default=False)
    can_create = db.Column(db.Boolean, default=False)
    can_edit_pendientes = db.Column(db.Boolean, default=False)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def can_create_tickets(self) -> bool:
        return self.is_admin or self.is_supervisor or self.can_create

    @property
    def can_edit_tickets(self) -> bool:
        return self.is_admin or self.is_supervisor or self.can_edit_pendientes

    @property
    def can_download_csv(self) -> bool:
        return self.is_admin or self.is_supervisor


class Sucursal(db.Model):
    codigo = db.Column(db.String(3), primary_key=True)
    region = db.Column(db.String(100), nullable=False)
    descripcion = db.Column(db.String(255), nullable=False)


class Ticket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fecha_captura = db.Column(db.Date, default=date.today, nullable=False)
    tipo_cliente = db.Column(db.String(20), nullable=False)
    tipo_orden = db.Column(db.String(100), nullable=False)
    sucursal_codigo = db.Column(db.String(3), nullable=False)
    sucursal_region = db.Column(db.String(100), nullable=False)
    sucursal_desc = db.Column(db.String(255), nullable=False)
    suscriptor = db.Column(db.String(10), nullable=False)
    celular = db.Column(db.String(12))
    estatus = db.Column(db.String(3), nullable=False, default='PEN')
    fecha_agenda = db.Column(db.Date)
    ult_llamada_fecha = db.Column(db.Date)
    ult_llamada_hora = db.Column(db.String(5))
    agendas_incumplidas = db.Column(db.Integer, default=0)
    fecha_orden_trabajo = db.Column(db.Date)
    num_llamadas_cliente = db.Column(db.Integer, default=0)
    observaciones = db.Column(db.Text)
    creador_id = db.Column(db.Integer, nullable=False)
    creador_email = db.Column(db.String(255), nullable=False)
    creador_nombre = db.Column(db.String(255), nullable=False)


ESTATUS_CHOICES = [
    ('PEN', 'Pendiente'),
    ('PRO', 'Programado'),
    ('ESP', 'En espera'),
    ('CAN', 'Cancelado'),
    ('REV', 'En revisión'),
    ('COR', 'Corregido'),
    ('ATE', 'Atendido'),
]


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Agente, int(user_id))


def init_database():
    db.create_all()
    load_sucursales_if_needed()
    create_admin_if_needed()


def create_admin_if_needed():
    if db.session.query(Agente).count() > 0:
        return
    admin_email = os.getenv('ADMIN_EMAIL', 'admin@mega.local').strip().lower()
    admin_password = os.getenv('ADMIN_PASSWORD', 'Mega#2025')
    admin = Agente(
        email=admin_email,
        nombre='Administrador',
        is_admin=True,
        is_supervisor=True,
        can_create=True,
        can_edit_pendientes=True,
    )
    admin.set_password(admin_password)
    db.session.add(admin)
    db.session.commit()


def load_sucursales_if_needed():
    if db.session.query(Sucursal).count() > 0:
        return
    csv_path = BASE_DIR / 'sucursales.csv'
    if not csv_path.exists():
        return
    with csv_path.open('r', encoding='utf-8-sig') as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            codigo = row.get('codigo')
            region = row.get('region')
            descripcion = row.get('descripcion')
            if not codigo or not region or not descripcion:
                continue
            codigo = str(codigo).strip().zfill(3)
            sucursal = Sucursal(codigo=codigo, region=region.strip(), descripcion=descripcion.strip())
            db.session.add(sucursal)
    db.session.commit()


@app.context_processor
def inject_permissions():
    return {
        'ESTATUS_CHOICES': ESTATUS_CHOICES,
    }


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        user = Agente.query.filter(func.lower(Agente.email) == email).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('dashboard'))
        flash('Correo o contraseña incorrectos')
    return render_template('login.html')


@app.route('/logout', methods=['GET', 'POST'])
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


@app.route('/')
@login_required
def dashboard():
    pendientes_status = ['PEN', 'PRO', 'ESP']
    total_pendientes = Ticket.query.filter(Ticket.estatus.in_(pendientes_status)).count()
    total_pro = Ticket.query.filter_by(estatus='PRO').count()
    total_esp = Ticket.query.filter_by(estatus='ESP').count()
    resumen = SimpleNamespace(
        total_pendientes=total_pendientes,
        total_pro=total_pro,
        total_esp=total_esp,
    )
    return render_template('dashboard.html', resumen=resumen)


def regiones_disponibles():
    regiones = db.session.query(Sucursal.region).distinct().order_by(Sucursal.region).all()
    return [r[0] for r in regiones]


@app.route('/pendientes')
@login_required
def pendientes():
    filtro_region = request.args.get('region', '').strip()
    pendientes_status = ['PEN', 'PRO', 'ESP']
    query = Ticket.query.filter(Ticket.estatus.in_(pendientes_status))
    if filtro_region:
        query = query.filter(Ticket.sucursal_region == filtro_region)
    tickets = query.order_by(func.random()).all()
    return render_template(
        'pendientes.html',
        tickets=tickets,
        regiones=regiones_disponibles(),
        filtro_region=filtro_region,
        puede_csv=current_user.can_download_csv,
    )


@app.route('/ate')
@login_required
def ate_list():
    filtro_region = request.args.get('region', '').strip()
    query = Ticket.query.filter_by(estatus='ATE')
    if filtro_region:
        query = query.filter(Ticket.sucursal_region == filtro_region)
    tickets = query.order_by(Ticket.fecha_captura.desc()).all()
    return render_template(
        'ate.html',
        tickets=tickets,
        regiones=regiones_disponibles(),
        filtro_region=filtro_region,
        puede_csv=current_user.can_download_csv,
    )


@app.route('/tickets/nuevo', methods=['GET', 'POST'])
@login_required
def nuevo_ticket():
    if not current_user.can_create_tickets:
        abort(403)
    form_data = SimpleNamespace(
        tipo_cliente='',
        tipo_orden='',
        sucursal_codigo='',
        suscriptor='',
        celular='',
        observaciones='',
    )
    if request.method == 'POST':
        form_data.tipo_cliente = request.form.get('tipo_cliente', '').strip().lower()
        form_data.tipo_orden = request.form.get('tipo_orden', '').strip()
        form_data.sucursal_codigo = request.form.get('sucursal_codigo', '').strip()
        form_data.suscriptor = request.form.get('suscriptor', '').strip()
        form_data.celular = request.form.get('celular', '').strip()
        form_data.observaciones = request.form.get('observaciones', '').strip()

        errors = []
        if form_data.tipo_cliente not in {'residencial', 'negocio'}:
            errors.append('El tipo de cliente debe ser Residencial o Negocio.')
        if not form_data.tipo_orden:
            errors.append('El tipo de orden es obligatorio.')
        codigo = form_data.sucursal_codigo.zfill(3)
        if not codigo.isdigit() or len(codigo) != 3:
            errors.append('El código de sucursal debe tener 3 dígitos.')
        sucursal = None
        if not errors:
            sucursal = Sucursal.query.filter_by(codigo=codigo).first()
            if not sucursal:
                errors.append('La sucursal no existe.')
        if not form_data.suscriptor.isdigit() or len(form_data.suscriptor) != 7:
            errors.append('El suscriptor debe contener 7 dígitos.')
        if form_data.celular and (not form_data.celular.isdigit() or not (10 <= len(form_data.celular) <= 12)):
            errors.append('El celular debe contener entre 10 y 12 dígitos.')

        if errors:
            for error in errors:
                flash(error)
        else:
            ticket = Ticket(
                tipo_cliente=form_data.tipo_cliente,
                tipo_orden=form_data.tipo_orden,
                sucursal_codigo=sucursal.codigo,
                sucursal_region=sucursal.region,
                sucursal_desc=sucursal.descripcion,
                suscriptor=form_data.suscriptor,
                celular=form_data.celular or None,
                observaciones=form_data.observaciones or None,
                creador_id=current_user.id,
                creador_email=current_user.email,
                creador_nombre=current_user.nombre,
            )
            db.session.add(ticket)
            db.session.commit()
            flash('Ticket creado correctamente.')
            return redirect(url_for('pendientes'))
    return render_template('nuevo.html', form_data=form_data)


@app.route('/ticket/<int:ticket_id>', methods=['GET', 'POST'])
@login_required
def ticket_detalle(ticket_id: int):
    ticket = Ticket.query.get_or_404(ticket_id)
    editable = current_user.can_edit_tickets
    if request.method == 'POST':
        if not editable:
            abort(403)
        estatus = request.form.get('estatus', ticket.estatus)
        if estatus not in {choice[0] for choice in ESTATUS_CHOICES}:
            flash('Estatus inválido.')
            return redirect(url_for('ticket_detalle', ticket_id=ticket.id))
        ticket.estatus = estatus
        ticket.fecha_agenda = parse_date(request.form.get('fecha_agenda'))
        ticket.ult_llamada_fecha = parse_date(request.form.get('ult_llamada_fecha'))
        ticket.ult_llamada_hora = request.form.get('ult_llamada_hora') or None
        ticket.agendas_incumplidas = parse_int(request.form.get('agendas_incumplidas'))
        ticket.fecha_orden_trabajo = parse_date(request.form.get('fecha_orden_trabajo'))
        ticket.num_llamadas_cliente = parse_int(request.form.get('num_llamadas_cliente'))
        ticket.observaciones = request.form.get('observaciones') or None
        db.session.commit()
        flash('Ticket actualizado.')
        return redirect(url_for('pendientes'))
    return render_template(
        'ticket_detalle.html',
        ticket=ticket,
        editable=editable,
        estatus_opciones=ESTATUS_CHOICES,
    )


@app.route('/ticket/<int:ticket_id>/reabrir', methods=['POST'])
@login_required
def reabrir_ticket(ticket_id: int):
    if not current_user.is_admin:
        abort(403)
    ticket = Ticket.query.get_or_404(ticket_id)
    if ticket.estatus != 'ATE':
        flash('Solo se pueden reabrir tickets en estatus ATE.')
    else:
        ticket.estatus = 'PEN'
        db.session.commit()
        flash('Ticket reabierto a pendientes.')
    return redirect(url_for('ate_list'))


@app.route('/reportes')
@login_required
def reportes():
    return render_template('reportes.html')


def ensure_csv_permission():
    if not current_user.can_download_csv:
        abort(403)


def csv_response(filename: str, headers, rows):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    csv_content = '\ufeff' + output.getvalue()
    response = Response(csv_content, mimetype='text/csv')
    response.headers['Content-Disposition'] = f'attachment; filename={filename}'
    return response


@app.route('/export/pendientes.csv')
@login_required
def export_pendientes():
    ensure_csv_permission()
    filtro_region = request.args.get('region', '').strip()
    pendientes_status = ['PEN', 'PRO', 'ESP']
    query = Ticket.query.filter(Ticket.estatus.in_(pendientes_status))
    if filtro_region:
        query = query.filter(Ticket.sucursal_region == filtro_region)
    query = query.order_by(Ticket.sucursal_region, Ticket.id)
    rows = [
        [
            t.id,
            t.fecha_captura.isoformat(),
            t.tipo_cliente,
            t.tipo_orden,
            t.sucursal_codigo,
            t.sucursal_region,
            t.sucursal_desc,
            t.suscriptor,
            t.celular or '',
            t.estatus,
            t.fecha_agenda.isoformat() if t.fecha_agenda else '',
            t.ult_llamada_fecha.isoformat() if t.ult_llamada_fecha else '',
            t.ult_llamada_hora or '',
            t.agendas_incumplidas or 0,
            t.fecha_orden_trabajo.isoformat() if t.fecha_orden_trabajo else '',
            t.num_llamadas_cliente or 0,
            t.observaciones or '',
        ]
        for t in query.all()
    ]
    headers = [
        'id', 'fecha_captura', 'tipo_cliente', 'tipo_orden', 'sucursal_codigo',
        'sucursal_region', 'sucursal_desc', 'suscriptor', 'celular', 'estatus',
        'fecha_agenda', 'ult_llamada_fecha', 'ult_llamada_hora',
        'agendas_incumplidas', 'fecha_orden_trabajo', 'num_llamadas_cliente',
        'observaciones'
    ]
    return csv_response('pendientes.csv', headers, rows)


@app.route('/export/ate.csv')
@login_required
def export_ate():
    ensure_csv_permission()
    filtro_region = request.args.get('region', '').strip()
    query = Ticket.query.filter_by(estatus='ATE')
    if filtro_region:
        query = query.filter(Ticket.sucursal_region == filtro_region)
    query = query.order_by(Ticket.sucursal_region, Ticket.id)
    rows = [
        [
            t.id,
            t.fecha_captura.isoformat(),
            t.tipo_cliente,
            t.tipo_orden,
            t.sucursal_codigo,
            t.sucursal_region,
            t.sucursal_desc,
            t.suscriptor,
            t.celular or '',
            t.ult_llamada_fecha.isoformat() if t.ult_llamada_fecha else '',
            t.ult_llamada_hora or '',
            t.observaciones or '',
        ]
        for t in query.all()
    ]
    headers = [
        'id', 'fecha_captura', 'tipo_cliente', 'tipo_orden', 'sucursal_codigo',
        'sucursal_region', 'sucursal_desc', 'suscriptor', 'celular',
        'ult_llamada_fecha', 'ult_llamada_hora', 'observaciones'
    ]
    return csv_response('ate.csv', headers, rows)


@app.route('/export/r1.csv')
@login_required
def export_r1():
    ensure_csv_permission()
    query = (
        db.session.query(
            Ticket.ult_llamada_fecha,
            Ticket.tipo_orden,
            func.count(Ticket.id)
        )
        .filter(Ticket.ult_llamada_fecha.isnot(None))
        .group_by(Ticket.ult_llamada_fecha, Ticket.tipo_orden)
        .order_by(Ticket.ult_llamada_fecha, Ticket.tipo_orden)
    )
    rows = [
        [fecha.isoformat(), tipo, conteo]
        for fecha, tipo, conteo in query.all()
    ]
    headers = ['fecha_ult_llamada', 'tipo_orden', 'conteo']
    return csv_response('r1.csv', headers, rows)


@app.route('/export/r2.csv')
@login_required
def export_r2():
    ensure_csv_permission()
    query = (
        db.session.query(
            Ticket.tipo_orden,
            Ticket.sucursal_region,
            Ticket.estatus,
            func.count(Ticket.id)
        )
        .group_by(Ticket.tipo_orden, Ticket.sucursal_region, Ticket.estatus)
        .order_by(Ticket.tipo_orden, Ticket.sucursal_region, Ticket.estatus)
    )
    rows = [
        [tipo, region, estatus, conteo]
        for tipo, region, estatus, conteo in query.all()
    ]
    headers = ['tipo_orden', 'region', 'estatus', 'conteo']
    return csv_response('r2.csv', headers, rows)


@app.route('/export/r3.csv')
@login_required
def export_r3():
    ensure_csv_permission()
    query = (
        db.session.query(
            Ticket.sucursal_region,
            func.count(Ticket.id)
        )
        .filter(
            Ticket.estatus == 'PEN',
            Ticket.tipo_orden.ilike('%sim%')
        )
        .group_by(Ticket.sucursal_region)
        .order_by(Ticket.sucursal_region)
    )
    rows = [[region, conteo] for region, conteo in query.all()]
    headers = ['region', 'pendientes_sim']
    return csv_response('r3.csv', headers, rows)


@app.route('/export/r4.csv')
@login_required
def export_r4():
    ensure_csv_permission()
    query = (
        db.session.query(
            Ticket.sucursal_region,
            func.count(Ticket.id)
        )
        .filter(
            Ticket.estatus == 'PEN',
            func.lower(Ticket.tipo_orden) == 'wifi ultra'
        )
        .group_by(Ticket.sucursal_region)
        .order_by(Ticket.sucursal_region)
    )
    rows = [[region, conteo] for region, conteo in query.all()]
    headers = ['region', 'pendientes_wifi_ultra']
    return csv_response('r4.csv', headers, rows)


@app.route('/export/r5.csv')
@login_required
def export_r5():
    ensure_csv_permission()
    query = (
        db.session.query(
            Ticket.ult_llamada_fecha,
            Ticket.sucursal_region,
            func.count(Ticket.id)
        )
        .filter(Ticket.estatus == 'PEN')
        .group_by(Ticket.ult_llamada_fecha, Ticket.sucursal_region)
        .order_by(Ticket.ult_llamada_fecha, Ticket.sucursal_region)
    )
    rows = [
        [fecha.isoformat() if fecha else '', region, conteo]
        for fecha, region, conteo in query.all()
    ]
    headers = ['fecha_ult_llamada', 'region', 'pendientes']
    return csv_response('r5.csv', headers, rows)


@app.route('/export/r6.csv')
@login_required
def export_r6():
    ensure_csv_permission()
    pendientes_repetidos = (
        db.session.query(Ticket.suscriptor)
        .filter(Ticket.estatus == 'PEN')
        .group_by(Ticket.suscriptor)
        .having(func.count(Ticket.id) > 1)
        .subquery()
    )
    query = (
        db.session.query(
            Ticket.ult_llamada_fecha,
            Ticket.ult_llamada_hora,
            Ticket.sucursal_region,
            func.count(Ticket.id)
        )
        .filter(
            Ticket.estatus == 'PEN',
            Ticket.suscriptor.in_(db.session.query(pendientes_repetidos.c.suscriptor))
        )
        .group_by(Ticket.ult_llamada_fecha, Ticket.ult_llamada_hora, Ticket.sucursal_region)
        .order_by(Ticket.ult_llamada_fecha, Ticket.ult_llamada_hora, Ticket.sucursal_region)
    )
    rows = [
        [
            fecha.isoformat() if fecha else '',
            hora or '',
            region,
            conteo,
        ]
        for fecha, hora, region, conteo in query.all()
    ]
    headers = ['fecha', 'hora', 'region', 'conteo']
    return csv_response('r6.csv', headers, rows)


def parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except ValueError:
        return None


def parse_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


if __name__ == '__main__':
    with app.app_context():
        init_database()
    port = int(os.getenv('APP_PORT', 5001))
    app.run(host='0.0.0.0', port=port, debug=True)
