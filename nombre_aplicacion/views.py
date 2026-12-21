import unicodedata
import re
from io import BytesIO
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.db.models import Sum, Count, Q
from django.utils import timezone
from datetime import timedelta

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

from .models import Perfil, Clinica, Producto, MovimientoInventario, OrdenCompra, Categoria, RegistroAuditoria
from .middleware import obtener_ip_actual


def _normalizar_texto_correo(texto):
    texto = unicodedata.normalize('NFKD', texto).encode('ASCII', 'ignore').decode('utf-8')
    texto = re.sub(r'[^a-zA-Z0-9]', '', texto.lower())
    return texto


def _generar_correo_unico(nombre, apellido, clinica=None):
    base_nombre = _normalizar_texto_correo(nombre) or "usuario"
    base_apellido = _normalizar_texto_correo(apellido) or "clinica"
    prefijo_base = f"{base_nombre}.{base_apellido}"

    dominio = "clinica.cl"
    if clinica and clinica.nombre:
        slug_clinica = _normalizar_texto_correo(clinica.nombre)
        if slug_clinica:
            dominio = f"{slug_clinica}.cl"

    correo_candidato = f"{prefijo_base}@{dominio}"
    contador = 2
    while User.objects.filter(username=correo_candidato).exists() or User.objects.filter(email=correo_candidato).exists():
        correo_candidato = f"{prefijo_base}{contador}@{dominio}"
        contador += 1

    return correo_candidato


def _obtener_contexto_jerarquia(user):
    perfil, _ = Perfil.objects.get_or_create(user=user)
    if user.is_superuser and perfil.jerarquia != 1:
        perfil.jerarquia = 1
        perfil.save()

    if not perfil.clinica:
        clinica_default, _ = Clinica.objects.get_or_create(nombre="Clínica Maro")
        perfil.clinica = clinica_default
        perfil.save()

    es_admin_global = (perfil.jerarquia == 1 or user.is_superuser)
    return perfil.clinica, perfil, es_admin_global


def _generar_prefijo_clinica(clinica):
    if not clinica or not clinica.nombre:
        return "CLI"
    palabras = [
        unicodedata.normalize('NFKD', p).encode('ASCII', 'ignore').decode('utf-8').upper()
        for p in clinica.nombre.split()
        if p.lower() not in ('de', 'del', 'la', 'las', 'el', 'los', 'y')
    ]
    if len(palabras) >= 3:
        prefijo = "".join(p[0] for p in palabras[:3])
    elif len(palabras) == 2:
        prefijo = palabras[0][0] + palabras[1][:2]
    elif len(palabras) == 1:
        prefijo = palabras[0][:3]
    else:
        prefijo = "CLI"
    return re.sub(r'[^A-Z0-9]', '', prefijo).ljust(3, 'X')[:3]


def _siguiente_codigo_clinica(clinica):
    prefijo = _generar_prefijo_clinica(clinica)
    siguiente_num = Producto.objects.filter(clinica=clinica).count() + 1
    codigo_cand = f"{prefijo}-{siguiente_num:03d}"
    while Producto.objects.filter(codigo=codigo_cand).exists():
        siguiente_num += 1
        codigo_cand = f"{prefijo}-{siguiente_num:03d}"
    return codigo_cand


def _paginar_queryset(request, queryset, por_pagina=15):
    paginator = Paginator(queryset, por_pagina)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Construir querystring conservando todos los filtros activos excepto 'page'
    params = request.GET.copy()
    if 'page' in params:
        del params['page']
    querystring_filtros = params.urlencode()
    return page_obj, querystring_filtros


def bienvenida(request):
    if request.user.is_authenticated:
        _, _, es_admin_global = _obtener_contexto_jerarquia(request.user)
        return redirect('panel_admin' if es_admin_global else 'panel')
    return render(request, 'bienvenida.html')


def registrar_usuario(request):
    ip = obtener_ip_actual()
    if request.method == 'POST':
        RegistroAuditoria.objects.create(
            usuario=None,
            usuario_nombre="Acceso Externo Bloqueado",
            cargo_usuario="No Autorizado",
            clinica=None,
            operacion='INSERT',
            tabla_afectada='Seguridad / Registro Público',
            detalle="Intento bloqueado de auto-registro público desde fuera de la administración.",
            ip_origen=ip
        )
    messages.error(request, 'El registro público está deshabilitado. Solicita tu cuenta institucional al Administrador General.')
    return redirect('bienvenida')


def iniciar_sesion(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip().lower()
        password = request.POST.get('password', '')
        ip = obtener_ip_actual()

        clave_intentos = f"login_intentos_{ip}_{username}"
        intentos_fallidos = cache.get(clave_intentos, 0)

        if intentos_fallidos >= 5:
            messages.error(request, 'Demasiados intentos fallidos. Por seguridad, espera 10 minutos antes de volver a intentar.')
            return redirect('bienvenida')

        user = authenticate(request, username=username, password=password)
        if user is not None:
            if not user.is_active:
                messages.error(request, 'Esta cuenta se encuentra deshabilitada. Contacta al Administrador General.')
                return redirect('bienvenida')

            cache.delete(clave_intentos)
            login(request, user)
            clinica_u, perfil_u, es_admin_global = _obtener_contexto_jerarquia(user)
            RegistroAuditoria.objects.create(
                usuario=user,
                usuario_nombre=f"{user.first_name} {user.last_name}".strip() or user.username,
                cargo_usuario="Administrador General" if es_admin_global else perfil_u.get_jerarquia_display(),
                clinica=clinica_u,
                operacion='SELECT',
                tabla_afectada='Acceso al Sistema',
                detalle=f"Inicio de sesión exitoso de '{user.first_name or user.username}'",
                ip_origen=ip
            )
            messages.success(request, f'¡Hola de nuevo, {user.first_name or user.username}!')
            if es_admin_global:
                return redirect('panel_admin')
            return redirect('panel')
        else:
            intentos_fallidos += 1
            cache.set(clave_intentos, intentos_fallidos, timeout=600)

            if intentos_fallidos == 5:
                RegistroAuditoria.objects.create(
                    usuario=None,
                    usuario_nombre=username or "Desconocido",
                    cargo_usuario="Alerta Seguridad",
                    clinica=None,
                    operacion='SELECT',
                    tabla_afectada='Seguridad / Bloqueo Login',
                    detalle=f"Bloqueo temporal (10 min) tras 5 intentos fallidos de inicio de sesión para '{username}'.",
                    ip_origen=ip
                )
            messages.error(request, 'Credenciales incorrectas. Verifica tu correo y contraseña.')
    return redirect('bienvenida')


def cerrar_sesion(request):
    logout(request)
    messages.info(request, 'Has cerrado sesión correctamente.')
    return redirect('bienvenida')


# 1. PANEL DE CONTROL POR CLÍNICA
@login_required
def panel(request):
    clinica, perfil, es_admin_global = _obtener_contexto_jerarquia(request.user)

    if es_admin_global:
        productos_qs = Producto.objects.filter(activo=True)
        vencimientos_proximos = MovimientoInventario.objects.filter(
            fecha_vencimiento__isnull=False
        ).order_by('fecha_vencimiento')[:5]
        ordenes_pendientes = OrdenCompra.objects.filter(
            estado__in=['PENDIENTE', 'ENVIADA']
        ).count()
    else:
        productos_qs = Producto.objects.filter(clinica=clinica, activo=True)
        vencimientos_proximos = MovimientoInventario.objects.filter(
            producto__clinica=clinica,
            fecha_vencimiento__isnull=False
        ).order_by('fecha_vencimiento')[:5]
        ordenes_pendientes = OrdenCompra.objects.filter(
            clinica=clinica,
            estado__in=['PENDIENTE', 'ENVIADA']
        ).count()

    total_productos = productos_qs.count()
    productos_criticos = [p for p in productos_qs if p.es_stock_critico]

    context = {
        'clinica': clinica,
        'perfil': perfil,
        'es_admin_global': es_admin_global,
        'total_productos': total_productos,
        'productos_criticos': productos_criticos,
        'cantidad_criticos': len(productos_criticos),
        'vencimientos_proximos': vencimientos_proximos,
        'ordenes_pendientes': ordenes_pendientes,
    }
    return render(request, 'panel.html', context)


# 2. CENTRO DE CONTROL EXCLUSIVO ADMINISTRADOR GENERAL
@login_required
def panel_admin(request):
    clinica, perfil, es_admin_global = _obtener_contexto_jerarquia(request.user)

    if not es_admin_global:
        messages.warning(request, 'Acceso restringido: Solo el Administrador General puede ingresar a este panel.')
        return redirect('panel')

    if request.method == 'POST':
        accion = request.POST.get('accion')

        if accion == 'crear_usuario_admin':
            nombre = request.POST.get('first_name', '').strip()
            apellido = request.POST.get('last_name', '').strip()
            telefono = request.POST.get('telefono', '').strip()
            clinica_id = request.POST.get('clinica_id')
            jerarquia = int(request.POST.get('jerarquia', 3))
            password = request.POST.get('password', '').strip()

            if not nombre or not apellido or not password:
                messages.error(request, 'Debes completar Nombre, Apellido y Contraseña.')
                return redirect('panel_admin')

            errores_clave = []
            if len(password) < 10:
                errores_clave.append("mínimo 10 caracteres")
            if not re.search(r'[A-Z]', password):
                errores_clave.append("al menos 1 letra mayúscula")
            if not re.search(r'[a-z]', password):
                errores_clave.append("al menos 1 letra minúscula")
            if not re.search(r'\d', password):
                errores_clave.append("al menos 1 número")
            if not re.search(r'[!@#$%^&*(),.?":{}|<>_\-\+\=]', password):
                errores_clave.append("al menos 1 carácter especial (ej: @, #, $, !, .)")

            if errores_clave:
                messages.error(request, f"Contraseña insegura. Debe incluir: {', '.join(errores_clave)}.")
                return redirect('panel_admin')

            clinica_asignada = Clinica.objects.filter(id=clinica_id).first() or clinica
            correo_generado = _generar_correo_unico(nombre, apellido, clinica_asignada)

            nuevo_usuario = User.objects.create_user(
                username=correo_generado,
                email=correo_generado,
                password=password,
                first_name=nombre,
                last_name=apellido
            )

            perfil_nuevo, _ = Perfil.objects.get_or_create(user=nuevo_usuario)
            perfil_nuevo.clinica = clinica_asignada
            perfil_nuevo.jerarquia = jerarquia
            perfil_nuevo.telefono = telefono[:8] if telefono else "00000000"
            perfil_nuevo.save()

            messages.success(
                request,
                f'Usuario "{nombre} {apellido}" creado en {clinica_asignada.nombre}. Correo asignado: {correo_generado}'
            )
            return redirect('panel_admin')

        if accion == 'crear_clinica':
            nombre = request.POST.get('nombre', '').strip()
            rut = request.POST.get('rut', '').strip()
            direccion = request.POST.get('direccion', '').strip()
            telefono = request.POST.get('telefono_contacto', '').strip()

            if nombre:
                Clinica.objects.get_or_create(
                    nombre=nombre,
                    defaults={'rut': rut, 'direccion': direccion, 'telefono_contacto': telefono}
                )
                messages.success(request, f'Sede "{nombre}" creada y habilitada en el sistema.')
            return redirect('panel_admin')

        if accion == 'actualizar_usuario':
            user_id = request.POST.get('user_id')
            nueva_jerarquia = int(request.POST.get('jerarquia', 3))
            nueva_clinica_id = request.POST.get('clinica_id')
            esta_activo = request.POST.get('is_active') == 'on'

            usuario_obj = get_object_or_404(User, id=user_id)
            if usuario_obj.id == request.user.id and not esta_activo:
                messages.error(request, 'Seguridad: No puedes desactivar tu propia cuenta.')
                return redirect('panel_admin')

            usuario_obj.is_active = esta_activo
            usuario_obj.save()

            perfil_obj, _ = Perfil.objects.get_or_create(user=usuario_obj)
            perfil_obj.jerarquia = nueva_jerarquia
            if nueva_clinica_id:
                perfil_obj.clinica = Clinica.objects.filter(id=nueva_clinica_id).first()
            perfil_obj.save()

            messages.success(request, f'Permisos de {usuario_obj.first_name or usuario_obj.username} actualizados.')
            return redirect('panel_admin')

        if accion == 'eliminar_usuario':
            user_id = request.POST.get('user_id')
            palabra_confirmacion = request.POST.get('confirmacion_texto', '').strip().upper()
            usuario_obj = get_object_or_404(User, id=user_id)

            if usuario_obj.id == request.user.id:
                messages.error(request, 'Seguridad: No puedes eliminar tu propia cuenta activa.')
                return redirect('panel_admin')

            if usuario_obj.is_superuser:
                messages.error(request, 'Seguridad: No está permitido eliminar la cuenta principal del administrador.')
                return redirect('panel_admin')

            if palabra_confirmacion != 'ELIMINAR':
                messages.error(request, 'Verificación fallida: Debes escribir exactamente ELIMINAR para borrar el usuario.')
                return redirect('panel_admin')

            nombre_eliminado = f"{usuario_obj.first_name} {usuario_obj.last_name}".strip() or usuario_obj.username
            usuario_obj.delete()
            messages.success(request, f'El usuario "{nombre_eliminado}" ha sido eliminado permanentemente del sistema.')
            return redirect('panel_admin')

        if accion == 'movimiento_admin':
            producto_id = request.POST.get('producto_id')
            tipo = request.POST.get('tipo_movimiento')
            cantidad = int(request.POST.get('cantidad') or 0)
            motivo = request.POST.get('motivo', '').strip()

            producto = get_object_or_404(Producto, id=producto_id)
            if tipo == 'INGRESO':
                producto.stock_actual += cantidad
            elif tipo == 'EGRESO':
                if producto.stock_actual < cantidad:
                    messages.error(request, f'Stock insuficiente en {producto.nombre}. Disponible: {producto.stock_actual}.')
                    return redirect('panel_admin')
                producto.stock_actual -= cantidad
            elif tipo == 'AJUSTE':
                producto.stock_actual = max(0, cantidad)

            producto.save()
            MovimientoInventario.objects.create(
                producto=producto,
                tipo_movimiento=tipo,
                cantidad=cantidad,
                motivo=motivo or 'Operación ejecutada desde Administración General',
                usuario=request.user
            )
            messages.success(request, f'Stock de {producto.nombre} ({producto.clinica.nombre}) actualizado a {producto.stock_actual}.')
            return redirect('panel_admin')

    clinicas = Clinica.objects.all().order_by('nombre')
    usuarios = User.objects.select_related('perfil', 'perfil__clinica').all().order_by('id')
    productos_todos = Producto.objects.select_related('clinica', 'categoria').all().order_by('clinica__nombre', 'codigo')
    productos_criticos = [p for p in productos_todos if p.es_stock_critico]
    ordenes_activas = OrdenCompra.objects.select_related('clinica').filter(estado__in=['PENDIENTE', 'ENVIADA']).order_by('-fecha_emision')
    ultimos_movimientos = MovimientoInventario.objects.select_related('producto', 'producto__clinica', 'usuario').order_by('-fecha_registro')[:10]

    context = {
        'clinicas': clinicas,
        'usuarios': usuarios,
        'productos_todos': productos_todos,
        'productos_criticos': productos_criticos,
        'ordenes_activas': ordenes_activas,
        'ultimos_movimientos': ultimos_movimientos,
        'total_clinicas': clinicas.count(),
        'total_usuarios': usuarios.count(),
        'total_productos': productos_todos.count(),
        'cantidad_criticos': len(productos_criticos),
    }
    return render(request, 'panel_admin.html', context)


# 3. CATÁLOGO DE PRODUCTOS (CON FILTROS COMBINADOS Y PAGINACIÓN)
@login_required
def productos(request):
    clinica, perfil, es_admin_global = _obtener_contexto_jerarquia(request.user)

    if request.method == 'POST':
        if perfil.jerarquia == 5:
            messages.error(request, 'Permiso denegado: El cargo Auditor es de solo lectura.')
            return redirect('productos')

        accion = request.POST.get('accion', 'crear')

        if accion == 'movimiento_rapido':
            producto_id = request.POST.get('producto_id')
            tipo_movimiento = request.POST.get('tipo_movimiento', 'EGRESO')
            cantidad = int(request.POST.get('cantidad') or 0)
            motivo = request.POST.get('motivo', '').strip()

            if perfil.jerarquia == 4 and tipo_movimiento != 'EGRESO':
                messages.error(request, 'El Personal Clínico solo puede registrar consumo de insumos.')
                return redirect('productos')

            producto = get_object_or_404(Producto, id=producto_id) if es_admin_global else get_object_or_404(Producto, id=producto_id, clinica=clinica)

            if cantidad <= 0 and tipo_movimiento != 'AJUSTE':
                messages.error(request, 'La cantidad debe ser mayor a 0.')
                return redirect('productos')

            if cantidad < 0:
                messages.error(request, 'La cantidad no puede ser negativa.')
                return redirect('productos')

            if tipo_movimiento == 'EGRESO':
                if producto.stock_actual < cantidad:
                    messages.error(request, f'Stock insuficiente para {producto.nombre}. Disponible: {producto.stock_actual}.')
                    return redirect('productos')
                producto.stock_actual -= cantidad
                texto_motivo = motivo or 'Uso clínico'
            elif tipo_movimiento == 'INGRESO':
                producto.stock_actual += cantidad
                texto_motivo = motivo or 'Reposición de stock'
            elif tipo_movimiento == 'AJUSTE':
                producto.stock_actual = cantidad
                texto_motivo = motivo or 'Corrección de inventario físico'

            producto.save()

            MovimientoInventario.objects.create(
                producto=producto,
                tipo_movimiento=tipo_movimiento,
                cantidad=cantidad,
                motivo=texto_motivo,
                usuario=request.user
            )

            messages.success(request, f'Stock de "{producto.nombre}" actualizado a {producto.stock_actual} {producto.unidad_medida}.')
            return redirect('productos')

        if perfil.jerarquia >= 4:
            messages.error(request, 'Tu cargo no permite crear, editar ni eliminar productos del catálogo.')
            return redirect('productos')

        if accion == 'eliminar':
            producto_id = request.POST.get('producto_id')
            producto = get_object_or_404(Producto, id=producto_id) if es_admin_global else get_object_or_404(Producto, id=producto_id, clinica=clinica)
            nombre_eliminado = f"[{producto.codigo}] {producto.nombre}"
            producto.delete()
            messages.success(request, f'El insumo "{nombre_eliminado}" ha sido eliminado del catálogo.')
            return redirect('productos')

        if accion == 'editar':
            producto_id = request.POST.get('producto_id')
            producto = get_object_or_404(Producto, id=producto_id) if es_admin_global else get_object_or_404(Producto, id=producto_id, clinica=clinica)

            stock_anterior = producto.stock_actual
            nuevo_stock = int(request.POST.get('stock_actual') if request.POST.get('stock_actual') not in [None, ''] else producto.stock_actual)
            fecha_venc = request.POST.get('fecha_vencimiento') or None

            producto.nombre = request.POST.get('nombre', producto.nombre).strip()
            categoria_id = request.POST.get('categoria')
            if categoria_id:
                producto.categoria = Categoria.objects.filter(id=categoria_id).first()
            else:
                producto.categoria = None
            producto.unidad_medida = request.POST.get('unidad_medida', producto.unidad_medida).strip()
            producto.stock_actual = max(0, nuevo_stock)
            producto.stock_minimo = max(0, int(request.POST.get('stock_minimo') or producto.stock_minimo))
            producto.fecha_vencimiento = fecha_venc
            producto.descripcion = request.POST.get('descripcion', '').strip()
            producto.activo = request.POST.get('activo') == 'on'
            producto.save()

            if stock_anterior != producto.stock_actual:
                MovimientoInventario.objects.create(
                    producto=producto,
                    tipo_movimiento='AJUSTE',
                    cantidad=producto.stock_actual,
                    fecha_vencimiento=fecha_venc,
                    motivo=f'Ajuste manual desde edición ({stock_anterior} → {producto.stock_actual})',
                    usuario=request.user
                )

            messages.success(request, f'Insumo "{producto.nombre}" actualizado correctamente.')
            return redirect('productos')

        clinica_destino_id = request.POST.get('clinica_id')
        clinica_destino = Clinica.objects.filter(id=clinica_destino_id).first() if (es_admin_global and clinica_destino_id) else clinica

        codigo = request.POST.get('codigo', '').strip().upper() or _siguiente_codigo_clinica(clinica_destino)
        nombre = request.POST.get('nombre', '').strip()
        categoria_id = request.POST.get('categoria')
        nueva_categoria = request.POST.get('nueva_categoria', '').strip()
        unidad_medida = request.POST.get('unidad_medida', 'Unidad').strip()
        stock_actual = int(request.POST.get('stock_actual') or 0)
        stock_minimo = int(request.POST.get('stock_minimo') or 10)
        fecha_vencimiento = request.POST.get('fecha_vencimiento') or None
        descripcion = request.POST.get('descripcion', '').strip()

        if Producto.objects.filter(codigo=codigo).exists():
            messages.error(request, f'El código "{codigo}" ya está registrado.')
            return redirect('productos')

        categoria_obj = None
        if nueva_categoria:
            categoria_obj, _ = Categoria.objects.get_or_create(nombre=nueva_categoria)
        elif categoria_id:
            categoria_obj = Categoria.objects.filter(id=categoria_id).first()

        producto = Producto.objects.create(
            clinica=clinica_destino,
            codigo=codigo,
            nombre=nombre,
            categoria=categoria_obj,
            unidad_medida=unidad_medida,
            stock_actual=stock_actual,
            stock_minimo=stock_minimo,
            fecha_vencimiento=fecha_vencimiento,
            descripcion=descripcion,
            activo=True
        )

        if stock_actual > 0:
            MovimientoInventario.objects.create(
                producto=producto,
                tipo_movimiento='INGRESO',
                cantidad=stock_actual,
                fecha_vencimiento=fecha_vencimiento,
                motivo='Stock inicial al crear el producto',
                usuario=request.user
            )

        messages.success(request, f'Insumo "{nombre}" ({codigo}) registrado en {clinica_destino.nombre}.')
        return redirect('productos')

    # Filtros GET
    qs = Producto.objects.select_related('clinica', 'categoria').all() if es_admin_global else Producto.objects.select_related('clinica', 'categoria').filter(clinica=clinica)
    clinica_filtro = request.GET.get('clinica', '')
    categoria_filtro = request.GET.get('categoria', '')
    estado_filtro = request.GET.get('estado', '')
    busqueda = request.GET.get('q', '').strip()

    if es_admin_global and clinica_filtro:
        qs = qs.filter(clinica_id=clinica_filtro)
    if categoria_filtro:
        qs = qs.filter(categoria_id=categoria_filtro)
    if busqueda:
        qs = qs.filter(
            Q(codigo__icontains=busqueda) |
            Q(nombre__icontains=busqueda) |
            Q(descripcion__icontains=busqueda)
        )

    qs = qs.order_by('clinica__nombre', 'codigo')
    if estado_filtro == 'critico':
        qs = [p for p in qs if p.activo and p.es_stock_critico]
    elif estado_filtro == 'disponible':
        qs = [p for p in qs if p.activo and not p.es_stock_critico]
    elif estado_filtro == 'inactivo':
        qs = qs.filter(activo=False)

    page_obj, querystring_filtros = _paginar_queryset(request, qs, por_pagina=15)

    categorias = Categoria.objects.all().order_by('nombre')
    clinicas = Clinica.objects.all().order_by('nombre')
    codigos_por_clinica = {str(c.id): _siguiente_codigo_clinica(c) for c in clinicas}
    primera_clinica = clinicas.first() if es_admin_global else clinica
    sugerencia_codigo = _siguiente_codigo_clinica(primera_clinica)

    context = {
        'productos': page_obj,
        'page_obj': page_obj,
        'querystring_filtros': querystring_filtros,
        'categorias': categorias,
        'clinicas': clinicas,
        'clinica_filtro': clinica_filtro,
        'categoria_filtro': categoria_filtro,
        'estado_filtro': estado_filtro,
        'busqueda': busqueda,
        'perfil': perfil,
        'es_admin_global': es_admin_global,
        'sugerencia_codigo': sugerencia_codigo,
        'codigos_por_clinica': codigos_por_clinica,
    }
    return render(request, 'productos.html', context)


# 4. MOVIMIENTOS DE INVENTARIO (CON FILTROS Y PAGINACIÓN)
@login_required
def movimientos(request):
    clinica, perfil, es_admin_global = _obtener_contexto_jerarquia(request.user)

    if request.method == 'POST':
        if perfil.jerarquia == 5:
            messages.error(request, 'El cargo Auditor es de solo lectura.')
            return redirect('movimientos')

        producto_id = request.POST.get('producto_id')
        tipo_movimiento = request.POST.get('tipo_movimiento')
        cantidad = int(request.POST.get('cantidad') or 0)
        numero_lote = request.POST.get('numero_lote', '').strip()
        fecha_vencimiento = request.POST.get('fecha_vencimiento') or None
        motivo = request.POST.get('motivo', '').strip()

        if perfil.jerarquia == 4 and tipo_movimiento != 'EGRESO':
            messages.error(request, 'El Personal Clínico solo puede registrar salidas o consumo de insumos.')
            return redirect('movimientos')

        producto = get_object_or_404(Producto, id=producto_id) if es_admin_global else get_object_or_404(Producto, id=producto_id, clinica=clinica)

        if cantidad <= 0 and tipo_movimiento != 'AJUSTE':
            messages.error(request, 'La cantidad debe ser mayor a 0.')
            return redirect('movimientos')

        if tipo_movimiento == 'INGRESO':
            producto.stock_actual += cantidad
        elif tipo_movimiento == 'EGRESO':
            if producto.stock_actual < cantidad:
                messages.error(request, f'Stock insuficiente. Disponible: {producto.stock_actual}.')
                return redirect('movimientos')
            producto.stock_actual -= cantidad
        elif tipo_movimiento == 'AJUSTE':
            producto.stock_actual = cantidad

        if fecha_vencimiento:
            producto.fecha_vencimiento = fecha_vencimiento

        producto.save()

        MovimientoInventario.objects.create(
            producto=producto,
            tipo_movimiento=tipo_movimiento,
            cantidad=cantidad,
            numero_lote=numero_lote if numero_lote else None,
            fecha_vencimiento=fecha_vencimiento,
            motivo=motivo,
            usuario=request.user
        )

        messages.success(request, f'{tipo_movimiento} registrado. Nuevo stock de {producto.nombre}: {producto.stock_actual}.')
        return redirect('movimientos')

    qs = MovimientoInventario.objects.select_related('producto', 'producto__clinica', 'usuario').all() if es_admin_global else MovimientoInventario.objects.filter(producto__clinica=clinica).select_related('producto', 'usuario')
    tipo_filtro = request.GET.get('tipo', '')
    clinica_filtro = request.GET.get('clinica', '')
    fecha_filtro = request.GET.get('fecha', '')
    busqueda = request.GET.get('q', '').strip()

    if tipo_filtro in ['INGRESO', 'EGRESO', 'AJUSTE']:
        qs = qs.filter(tipo_movimiento=tipo_filtro)
    if es_admin_global and clinica_filtro:
        qs = qs.filter(producto__clinica_id=clinica_filtro)
    if fecha_filtro:
        qs = qs.filter(fecha_registro__date=fecha_filtro)
    if busqueda:
        qs = qs.filter(
            Q(producto__nombre__icontains=busqueda) |
            Q(producto__codigo__icontains=busqueda) |
            Q(motivo__icontains=busqueda) |
            Q(usuario__first_name__icontains=busqueda) |
            Q(usuario__username__icontains=busqueda)
        )

    qs = qs.order_by('-fecha_registro')
    page_obj, querystring_filtros = _paginar_queryset(request, qs, por_pagina=15)
    productos_disponibles = Producto.objects.select_related('clinica').filter(activo=True).order_by('clinica__nombre', 'nombre') if es_admin_global else Producto.objects.filter(clinica=clinica, activo=True).order_by('nombre')

    context = {
        'movimientos': page_obj,
        'page_obj': page_obj,
        'querystring_filtros': querystring_filtros,
        'productos': productos_disponibles,
        'clinicas': Clinica.objects.all().order_by('nombre'),
        'tipo_filtro': tipo_filtro,
        'clinica_filtro': clinica_filtro,
        'fecha_filtro': fecha_filtro,
        'busqueda': busqueda,
        'perfil': perfil,
        'es_admin_global': es_admin_global,
    }
    return render(request, 'movimientos.html', context)


# 5. ÓRDENES DE COMPRA (CREACIÓN, DETECCIÓN AUTOMÁTICA DE FALTANTES, EDICIÓN, PAGINACIÓN Y WORD)
def _construir_texto_faltantes(clinica):
    productos_qs = Producto.objects.filter(clinica=clinica, activo=True).order_by('codigo')
    faltantes = [p for p in productos_qs if p.es_stock_critico]
    if not faltantes:
        return "", 0
    lineas = []
    for p in faltantes:
        deficit = max(p.stock_minimo - p.stock_actual, 0)
        sugerido = deficit + max(5, int(p.stock_minimo * 0.5))
        lineas.append(
            f"- [{p.codigo}] {p.nombre} ({p.unidad_medida}) | Stock actual: {p.stock_actual} | Mínimo requerido: {p.stock_minimo} | Solicitar: {sugerido} {p.unidad_medida}"
        )
    return "\n".join(lineas), len(faltantes)


@login_required
def ordenes_compra(request):
    clinica, perfil, es_admin_global = _obtener_contexto_jerarquia(request.user)

    if request.method == 'POST':
        if perfil.jerarquia >= 4:
            messages.error(request, 'Tu cargo no permite crear ni modificar órdenes de compra.')
            return redirect('ordenes_compra')

        accion = request.POST.get('accion', 'crear')

        if accion == 'editar':
            orden_id = request.POST.get('orden_id')
            orden = get_object_or_404(OrdenCompra, id=orden_id) if es_admin_global else get_object_or_404(OrdenCompra, id=orden_id, clinica=clinica)

            orden.proveedor = request.POST.get('proveedor', orden.proveedor).strip()
            orden.estado = request.POST.get('estado', orden.estado)
            orden.observaciones = request.POST.get('observaciones', '').strip()
            if es_admin_global and request.POST.get('clinica_id'):
                nueva_c = Clinica.objects.filter(id=request.POST.get('clinica_id')).first()
                if nueva_c:
                    orden.clinica = nueva_c
            orden.save()

            messages.success(request, f'Orden {orden.numero_orden} actualizada correctamente.')
            if request.POST.get('descargar_word') == '1':
                return redirect('descargar_orden_word', orden_id=orden.id)
            return redirect('ordenes_compra')

        if accion == 'cambiar_estado':
            orden_id = request.POST.get('orden_id')
            nuevo_estado = request.POST.get('nuevo_estado')
            orden = get_object_or_404(OrdenCompra, id=orden_id) if es_admin_global else get_object_or_404(OrdenCompra, id=orden_id, clinica=clinica)
            orden.estado = nuevo_estado
            orden.save()
            messages.success(request, f'Orden {orden.numero_orden} actualizada a: {orden.get_estado_display()}.')
            return redirect('ordenes_compra')

        if accion == 'eliminar':
            orden_id = request.POST.get('orden_id')
            orden = get_object_or_404(OrdenCompra, id=orden_id) if es_admin_global else get_object_or_404(OrdenCompra, id=orden_id, clinica=clinica)
            num_elim = orden.numero_orden
            orden.delete()
            messages.success(request, f'Orden de compra {num_elim} eliminada.')
            return redirect('ordenes_compra')

        numero_orden = request.POST.get('numero_orden', '').strip().upper()
        proveedor = request.POST.get('proveedor', '').strip() or "Proveedor General Insumos Clínicos"
        observaciones = request.POST.get('observaciones', '').strip()
        clinica_destino_id = request.POST.get('clinica_id')
        clinica_destino = Clinica.objects.filter(id=clinica_destino_id).first() if (es_admin_global and clinica_destino_id) else clinica

        if accion == 'generar_faltantes_auto':
            texto_faltantes, cant_faltantes = _construir_texto_faltantes(clinica_destino)
            if cant_faltantes == 0:
                messages.info(request, f'{clinica_destino.nombre} no tiene insumos faltantes bajo stock mínimo en este momento.')
                return redirect('ordenes_compra')
            observaciones = f"Reposición automática de {cant_faltantes} insumos bajo stock mínimo:\n{texto_faltantes}"
            if not numero_orden:
                numero_orden = f"OC-{timezone.now().strftime('%Y%m')}-{OrdenCompra.objects.count() + 1:03d}"

        if OrdenCompra.objects.filter(numero_orden=numero_orden).exists():
            numero_orden = f"OC-{timezone.now().strftime('%Y%m%d')}-{OrdenCompra.objects.count() + 1:03d}"

        nueva_orden = OrdenCompra.objects.create(
            clinica=clinica_destino,
            numero_orden=numero_orden,
            proveedor=proveedor,
            observaciones=observaciones,
            estado='PENDIENTE',
            creada_por=request.user
        )

        messages.success(request, f'Orden de compra {numero_orden} generada para {clinica_destino.nombre}.')
        if request.POST.get('descargar_word') == '1':
            return redirect('descargar_orden_word', orden_id=nueva_orden.id)
        return redirect('ordenes_compra')

    qs = OrdenCompra.objects.select_related('clinica', 'creada_por').all() if es_admin_global else OrdenCompra.objects.filter(clinica=clinica).select_related('creada_por')
    estado_filtro = request.GET.get('estado', '')
    clinica_filtro = request.GET.get('clinica', '')
    busqueda = request.GET.get('q', '').strip()

    if estado_filtro in ['PENDIENTE', 'ENVIADA', 'RECIBIDA', 'CANCELADA']:
        qs = qs.filter(estado=estado_filtro)
    if es_admin_global and clinica_filtro:
        qs = qs.filter(clinica_id=clinica_filtro)
    if busqueda:
        qs = qs.filter(
            Q(numero_orden__icontains=busqueda) |
            Q(proveedor__icontains=busqueda) |
            Q(observaciones__icontains=busqueda)
        )

    qs = qs.order_by('-fecha_emision', '-id')
    page_obj, querystring_filtros = _paginar_queryset(request, qs, por_pagina=12)

    productos_qs = Producto.objects.filter(activo=True) if es_admin_global else Producto.objects.filter(clinica=clinica, activo=True)
    productos_criticos = [p for p in productos_qs if p.es_stock_critico]
    clinicas_todas = Clinica.objects.all().order_by('nombre')

    faltantes_por_clinica = {}
    for c in clinicas_todas:
        txt, _ = _construir_texto_faltantes(c)
        faltantes_por_clinica[str(c.id)] = txt

    sugerencia_oc = f"OC-{timezone.now().strftime('%Y%m')}-{OrdenCompra.objects.count() + 1:03d}"

    context = {
        'ordenes': page_obj,
        'page_obj': page_obj,
        'querystring_filtros': querystring_filtros,
        'estado_filtro': estado_filtro,
        'clinica_filtro': clinica_filtro,
        'busqueda': busqueda,
        'productos_criticos': productos_criticos,
        'sugerencia_oc': sugerencia_oc,
        'clinicas': clinicas_todas,
        'clinica_actual': clinica,
        'faltantes_por_clinica': faltantes_por_clinica,
        'perfil': perfil,
        'es_admin_global': es_admin_global,
    }
    return render(request, 'ordenes_compra.html', context)


def _set_cell_shading(cell, color_hex):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top=100, bottom=100, left=140, right=140):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement('w:tcMar')
    for m, val in [('top', top), ('bottom', bottom), ('left', left), ('right', right)]:
        node = OxmlElement(f'w:{m}')
        node.set(qn('w:w'), str(val))
        node.set(qn('w:type'), 'dxa')
        tcMar.append(node)
    tcPr.append(tcMar)


@login_required
def descargar_orden_word(request, orden_id):
    clinica, perfil, es_admin_global = _obtener_contexto_jerarquia(request.user)
    orden = get_object_or_404(OrdenCompra, id=orden_id) if es_admin_global else get_object_or_404(OrdenCompra, id=orden_id, clinica=clinica)
    c_obj = orden.clinica

    nombre_lower = (c_obj.nombre or "").lower()
    if "diente feliz" in nombre_lower:
        color_primario_hex = "0F766E"
        color_suave_hex = "F0FDFA"
        rgb_primario = RGBColor(15, 118, 110)
    else:
        color_primario_hex = "1E293B"
        color_suave_hex = "F8FAFC"
        rgb_primario = RGBColor(30, 41, 59)

    doc = Document()

    for section in doc.sections:
        section.top_margin = Inches(0.65)
        section.bottom_margin = Inches(0.65)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)

    tabla_header = doc.add_table(rows=1, cols=2)
    tabla_header.alignment = WD_TABLE_ALIGNMENT.CENTER
    tabla_header.autofit = False
    tabla_header.columns[0].width = Inches(4.4)
    tabla_header.columns[1].width = Inches(2.7)

    celda_izq = tabla_header.cell(0, 0)
    celda_der = tabla_header.cell(0, 1)
    _set_cell_shading(celda_izq, color_primario_hex)
    _set_cell_shading(celda_der, color_primario_hex)
    _set_cell_margins(celda_izq, top=160, bottom=160, left=200, right=140)
    _set_cell_margins(celda_der, top=160, bottom=160, left=140, right=200)

    p_clinica = celda_izq.paragraphs[0]
    p_clinica.paragraph_format.space_after = Pt(2)
    r_titulo = p_clinica.add_run(c_obj.nombre.upper())
    r_titulo.bold = True
    r_titulo.font.size = Pt(16)
    r_titulo.font.color.rgb = RGBColor(255, 255, 255)

    p_datos_cli = celda_izq.add_paragraph()
    p_datos_cli.paragraph_format.space_after = Pt(0)
    detalles_cli = []
    if c_obj.rut:
        detalles_cli.append(f"RUT: {c_obj.rut}")
    if c_obj.direccion:
        detalles_cli.append(f"Dirección: {c_obj.direccion}")
    if c_obj.telefono_contacto:
        detalles_cli.append(f"Teléfono: {c_obj.telefono_contacto}")
    r_sub = p_datos_cli.add_run(" | ".join(detalles_cli) if detalles_cli else "Gestión de Abastecimiento e Inventario Clínico")
    r_sub.font.size = Pt(8.5)
    r_sub.font.color.rgb = RGBColor(226, 232, 240)

    p_oc_titulo = celda_der.paragraphs[0]
    p_oc_titulo.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_oc_titulo.paragraph_format.space_after = Pt(2)
    r_oc_lbl = p_oc_titulo.add_run("ORDEN DE COMPRA")
    r_oc_lbl.bold = True
    r_oc_lbl.font.size = Pt(11)
    r_oc_lbl.font.color.rgb = RGBColor(203, 213, 225)

    p_oc_num = celda_der.add_paragraph()
    p_oc_num.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_oc_num.paragraph_format.space_after = Pt(0)
    r_oc_val = p_oc_num.add_run(orden.numero_orden)
    r_oc_val.bold = True
    r_oc_val.font.size = Pt(14)
    r_oc_val.font.color.rgb = RGBColor(255, 255, 255)

    doc.add_paragraph().paragraph_format.space_after = Pt(4)

    tabla_info = doc.add_table(rows=3, cols=2)
    tabla_info.alignment = WD_TABLE_ALIGNMENT.CENTER
    tabla_info.autofit = False
    tabla_info.columns[0].width = Inches(3.55)
    tabla_info.columns[1].width = Inches(3.55)

    fecha_str = orden.fecha_emision.strftime("%d/%m/%Y") if orden.fecha_emision else timezone.localtime().strftime("%d/%m/%Y")
    emitido_por = f"{orden.creada_por.first_name} {orden.creada_por.last_name}".strip() if orden.creada_por else "Administración Clínica"
    if not emitido_por and orden.creada_por:
        emitido_por = orden.creada_por.username

    datos_ficha = [
        [("Sede Solicitante: ", c_obj.nombre), ("Fecha de Emisión: ", fecha_str)],
        [("Proveedor Asignado: ", orden.proveedor), ("Estado de Orden: ", orden.get_estado_display())],
        [("Responsable Emisión: ", emitido_por), ("N° Documento: ", orden.numero_orden)],
    ]

    for row_idx, fila in enumerate(datos_ficha):
        for col_idx, (etiqueta, valor) in enumerate(fila):
            cell = tabla_info.cell(row_idx, col_idx)
            _set_cell_shading(cell, color_suave_hex)
            _set_cell_margins(cell, top=80, bottom=80, left=140, right=140)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            r1 = p.add_run(etiqueta)
            r1.bold = True
            r1.font.size = Pt(9.5)
            r1.font.color.rgb = rgb_primario
            r2 = p.add_run(str(valor))
            r2.font.size = Pt(9.5)
            r2.font.color.rgb = RGBColor(30, 41, 59)

    doc.add_paragraph().paragraph_format.space_after = Pt(6)

    p_sec = doc.add_paragraph()
    p_sec.paragraph_format.space_after = Pt(4)
    r_sec = p_sec.add_run("DETALLE DE INSUMOS SOLICITADOS")
    r_sec.bold = True
    r_sec.font.size = Pt(11)
    r_sec.font.color.rgb = rgb_primario

    items_tabla = []
    if orden.observaciones:
        patron = re.compile(
            r'-\s*\[(?P<codigo>[^\]]+)\]\s*(?P<nombre>.+?)\s*\((?P<unidad>[^)]+)\)\s*\|\s*Stock actual:\s*(?P<actual>\d+)\s*\|\s*Mínimo requerido:\s*(?P<minimo>\d+)\s*\|\s*Solicitar:\s*(?P<solicitar>\d+)'
        )
        for linea in orden.observaciones.splitlines():
            m = patron.search(linea.strip())
            if m:
                items_tabla.append((
                    m.group('codigo'),
                    m.group('nombre'),
                    m.group('unidad'),
                    m.group('actual'),
                    m.group('minimo'),
                    m.group('solicitar'),
                ))

    if not items_tabla:
        productos_criticos_cli = [p for p in Producto.objects.filter(clinica=c_obj, activo=True).order_by('codigo') if p.es_stock_critico]
        for p in productos_criticos_cli:
            deficit = max(p.stock_minimo - p.stock_actual, 0)
            sugerido = deficit + max(5, int(p.stock_minimo * 0.5))
            items_tabla.append((
                p.codigo,
                p.nombre,
                p.unidad_medida,
                str(p.stock_actual),
                str(p.stock_minimo),
                str(sugerido),
            ))

    if items_tabla:
        tabla_items = doc.add_table(rows=1, cols=6)
        tabla_items.alignment = WD_TABLE_ALIGNMENT.CENTER
        tabla_items.autofit = False

        anchos = [Inches(0.85), Inches(2.75), Inches(0.85), Inches(0.85), Inches(0.85), Inches(0.95)]
        encabezados = ["Código", "Insumo Clínico", "Unidad", "Stock Act.", "Stock Mín.", "Solicitar"]

        hdr_cells = tabla_items.rows[0].cells
        for i, titulo_col in enumerate(encabezados):
            hdr_cells[i].width = anchos[i]
            _set_cell_shading(hdr_cells[i], color_primario_hex)
            _set_cell_margins(hdr_cells[i], top=100, bottom=100, left=80, right=80)
            hdr_cells[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = hdr_cells[i].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i >= 2 else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(titulo_col)
            r.bold = True
            r.font.size = Pt(8.5)
            r.font.color.rgb = RGBColor(255, 255, 255)

        for idx_row, fila_item in enumerate(items_tabla):
            row_cells = tabla_items.add_row().cells
            fondo_fila = "FFFFFF" if idx_row % 2 == 0 else color_suave_hex
            for i, valor_celda in enumerate(fila_item):
                row_cells[i].width = anchos[i]
                _set_cell_shading(row_cells[i], fondo_fila)
                _set_cell_margins(row_cells[i], top=75, bottom=75, left=80, right=80)
                row_cells[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = row_cells[i].paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i >= 2 else WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.space_after = Pt(0)
                r = p.add_run(valor_celda)
                r.font.size = Pt(8.5)
                if i in (0, 5):
                    r.bold = True
                if i == 5:
                    r.font.color.rgb = rgb_primario
                else:
                    r.font.color.rgb = RGBColor(30, 41, 59)

    if orden.observaciones:
        doc.add_paragraph().paragraph_format.space_after = Pt(6)
        p_obs_tit = doc.add_paragraph()
        p_obs_tit.paragraph_format.space_after = Pt(3)
        r_obs_tit = p_obs_tit.add_run("DETALLE Y OBSERVACIONES DE LA ORDEN")
        r_obs_tit.bold = True
        r_obs_tit.font.size = Pt(10)
        r_obs_tit.font.color.rgb = rgb_primario

        tabla_obs = doc.add_table(rows=1, cols=1)
        tabla_obs.alignment = WD_TABLE_ALIGNMENT.CENTER
        tabla_obs.autofit = False
        tabla_obs.columns[0].width = Inches(7.1)
        c_obs = tabla_obs.cell(0, 0)
        _set_cell_shading(c_obs, color_suave_hex)
        _set_cell_margins(c_obs, top=100, bottom=100, left=140, right=140)
        p_obs = c_obs.paragraphs[0]
        p_obs.paragraph_format.space_after = Pt(0)
        r_obs = p_obs.add_run(orden.observaciones)
        r_obs.font.size = Pt(8.5)
        r_obs.font.color.rgb = RGBColor(51, 65, 85)

    doc.add_paragraph().paragraph_format.space_after = Pt(24)
    tabla_firmas = doc.add_table(rows=1, cols=2)
    tabla_firmas.alignment = WD_TABLE_ALIGNMENT.CENTER
    tabla_firmas.autofit = False
    tabla_firmas.columns[0].width = Inches(3.55)
    tabla_firmas.columns[1].width = Inches(3.55)

    for idx_f, leyenda in enumerate([
        f"_______________________________\nSolicitado por: {emitido_por}\n{c_obj.nombre}",
        "_______________________________\nAutorizado por: Dirección / Administración\nTimbre y Firma"
    ]):
        c_f = tabla_firmas.cell(0, idx_f)
        p_f = c_f.paragraphs[0]
        p_f.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_f = p_f.add_run(leyenda)
        r_f.font.size = Pt(8.5)
        r_f.font.color.rgb = RGBColor(71, 85, 105)

    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    slug_clinica = _normalizar_texto_correo(c_obj.nombre)
    nombre_archivo = f"{orden.numero_orden}_{slug_clinica}.docx"
    response = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    )
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    return response


# 6. REPORTES E INDICADORES
@login_required
def reportes(request):
    clinica, perfil, es_admin_global = _obtener_contexto_jerarquia(request.user)

    if es_admin_global:
        productos_qs = Producto.objects.select_related('clinica', 'categoria').filter(activo=True)
        movimientos_qs = MovimientoInventario.objects.select_related('producto', 'producto__clinica').all()
        resumen_categorias = Categoria.objects.annotate(
            total_insumos=Count('producto'),
            stock_acumulado=Sum('producto__stock_actual')
        )
    else:
        productos_qs = Producto.objects.select_related('clinica', 'categoria').filter(clinica=clinica, activo=True)
        movimientos_qs = MovimientoInventario.objects.filter(producto__clinica=clinica)
        resumen_categorias = Categoria.objects.filter(producto__clinica=clinica).annotate(
            total_insumos=Count('producto'),
            stock_acumulado=Sum('producto__stock_actual')
        )

    total_ingresos = movimientos_qs.filter(tipo_movimiento='INGRESO').aggregate(total=Sum('cantidad'))['total'] or 0
    total_egresos = movimientos_qs.filter(tipo_movimiento='EGRESO').aggregate(total=Sum('cantidad'))['total'] or 0
    stock_total_unidades = productos_qs.aggregate(total=Sum('stock_actual'))['total'] or 0

    productos_criticos = [p for p in productos_qs if p.es_stock_critico]
    limite_vencimiento = timezone.now().date() + timedelta(days=45)

    lotes_riesgo = movimientos_qs.filter(
        fecha_vencimiento__isnull=False,
        fecha_vencimiento__lte=limite_vencimiento
    ).order_by('fecha_vencimiento')

    page_obj, querystring_filtros = _paginar_queryset(request, productos_qs.order_by('clinica__nombre', 'stock_actual'), por_pagina=15)

    context = {
        'clinica': clinica,
        'perfil': perfil,
        'es_admin_global': es_admin_global,
        'total_ingresos': total_ingresos,
        'total_egresos': total_egresos,
        'stock_total_unidades': stock_total_unidades,
        'productos_criticos': productos_criticos,
        'lotes_riesgo': lotes_riesgo,
        'resumen_categorias': resumen_categorias,
        'productos': page_obj,
        'page_obj': page_obj,
        'querystring_filtros': querystring_filtros,
    }
    return render(request, 'reportes.html', context)


# 7. BITÁCORA DE AUDITORÍA (CON FILTROS AVANZADOS Y PAGINACIÓN)
@login_required
def auditoria(request):
    clinica, perfil, es_admin_global = _obtener_contexto_jerarquia(request.user)

    if not es_admin_global and perfil.jerarquia != 2:
        messages.error(request, 'Acceso denegado: La auditoría es exclusiva del Administrador General y del Director de cada Clínica.')
        return redirect('panel')

    if es_admin_global:
        registros_qs = RegistroAuditoria.objects.select_related('clinica', 'usuario').all()
        clinica_filtro = request.GET.get('clinica', '')
        if clinica_filtro:
            registros_qs = registros_qs.filter(clinica_id=clinica_filtro)
    else:
        registros_qs = RegistroAuditoria.objects.select_related('clinica', 'usuario').filter(clinica=clinica)
        clinica_filtro = str(clinica.id)

    operacion_filtro = request.GET.get('operacion', '').upper()
    seccion_filtro = request.GET.get('seccion', '').strip()
    fecha_filtro = request.GET.get('fecha', '').strip()
    busqueda = request.GET.get('q', '').strip()

    if operacion_filtro in ['INSERT', 'SELECT', 'UPDATE', 'DELETE']:
        registros_qs = registros_qs.filter(operacion=operacion_filtro)

    if seccion_filtro:
        registros_qs = registros_qs.filter(tabla_afectada__iexact=seccion_filtro)

    if fecha_filtro:
        registros_qs = registros_qs.filter(fecha_hora__date=fecha_filtro)

    if busqueda:
        registros_qs = registros_qs.filter(
            Q(usuario_nombre__icontains=busqueda) |
            Q(cargo_usuario__icontains=busqueda) |
            Q(tabla_afectada__icontains=busqueda) |
            Q(detalle__icontains=busqueda)
        )

    base_conteo = RegistroAuditoria.objects.all() if es_admin_global else RegistroAuditoria.objects.filter(clinica=clinica)
    total_insert = base_conteo.filter(operacion='INSERT').count()
    total_select = base_conteo.filter(operacion='SELECT').count()
    total_update = base_conteo.filter(operacion='UPDATE').count()
    total_delete = base_conteo.filter(operacion='DELETE').count()

    secciones_disponibles = (
        base_conteo.values_list('tabla_afectada', flat=True)
        .distinct()
        .order_by('tabla_afectada')
    )

    page_obj, querystring_filtros = _paginar_queryset(request, registros_qs, por_pagina=15)

    context = {
        'clinica': clinica,
        'perfil': perfil,
        'es_admin_global': es_admin_global,
        'clinicas': Clinica.objects.all().order_by('nombre'),
        'secciones_disponibles': secciones_disponibles,
        'registros': page_obj,
        'page_obj': page_obj,
        'querystring_filtros': querystring_filtros,
        'operacion_filtro': operacion_filtro,
        'clinica_filtro': clinica_filtro,
        'seccion_filtro': seccion_filtro,
        'fecha_filtro': fecha_filtro,
        'busqueda': busqueda,
        'total_insert': total_insert,
        'total_select': total_select,
        'total_update': total_update,
        'total_delete': total_delete,
    }
    return render(request, 'auditoria.html', context)


def mi_error_404(request, exception=None):
    return render(request, '404.html', status=404)