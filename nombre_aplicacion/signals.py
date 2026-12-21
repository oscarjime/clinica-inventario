from django.db.models.signals import pre_save, post_save, post_delete
from django.dispatch import receiver
from django.contrib.auth.models import User
from .models import Clinica, Perfil, Categoria, Producto, MovimientoInventario, OrdenCompra, RegistroAuditoria
from .middleware import obtener_usuario_actual, obtener_ip_actual

MODELOS_AUDITADOS = (Clinica, Perfil, Categoria, Producto, MovimientoInventario, OrdenCompra, User)

NOMBRES_MODULOS = {
    'Clinica': 'Sedes Clínicas',
    'Perfil': 'Permisos y Cargos',
    'Categoria': 'Categorías de Insumos',
    'Producto': 'Catálogo de Insumos',
    'MovimientoInventario': 'Movimientos de Stock',
    'OrdenCompra': 'Órdenes de Compra',
    'User': 'Cuentas de Usuario',
}

CAMPOS_IGNORADOS = {'id', 'password', 'last_login', 'date_joined', 'fecha_registro', 'fecha_emision', 'is_staff', 'is_superuser', 'username'}

ETIQUETAS_CAMPOS = {
    'nombre': 'Nombre',
    'rut': 'RUT',
    'direccion': 'Dirección',
    'telefono_contacto': 'Teléfono contacto',
    'clinica': 'Clínica asignada',
    'jerarquia': 'Cargo / Rol',
    'telefono': 'Teléfono',
    'categoria': 'Categoría',
    'codigo': 'Código',
    'unidad_medida': 'Unidad de medida',
    'stock_actual': 'Stock actual',
    'stock_minimo': 'Stock mínimo',
    'descripcion': 'Descripción',
    'activo': 'Estado activo',
    'tipo_movimiento': 'Tipo de movimiento',
    'cantidad': 'Cantidad',
    'numero_lote': 'Número de lote',
    'fecha_vencimiento': 'Fecha de vencimiento',
    'motivo': 'Motivo',
    'numero_orden': 'Número de orden',
    'proveedor': 'Proveedor',
    'observaciones': 'Observaciones',
    'estado': 'Estado de orden',
    'first_name': 'Nombre',
    'last_name': 'Apellido',
    'email': 'Correo',
    'is_active': 'Acceso habilitado',
}


def _obtener_clinica_instancia(instance):
    if isinstance(instance, Clinica):
        return instance
    if hasattr(instance, 'clinica') and instance.clinica:
        return instance.clinica
    if hasattr(instance, 'producto') and instance.producto:
        return instance.producto.clinica
    if isinstance(instance, User):
        perfil = Perfil.objects.filter(user=instance).first()
        return perfil.clinica if perfil else None
    return None


def _formatear_valor(instance, field, val):
    if val is None or val == '':
        return 'Vacío'
    if isinstance(val, bool):
        return 'Sí' if val else 'No'
    if field.name == 'jerarquia' and hasattr(instance, 'get_jerarquia_display'):
        return dict(Perfil.JERARQUIAS).get(val, str(val))
    if field.name == 'estado' and hasattr(instance, 'get_estado_display'):
        return dict(OrdenCompra.ESTADOS).get(val, str(val))
    if field.is_relation and field.related_model:
        rel_obj = field.related_model.objects.filter(pk=val).first()
        return str(rel_obj) if rel_obj else str(val)
    return str(val)


def _grabar_bitacora(operacion, modulo, detalle, clinica=None, registro_id=''):
    user = obtener_usuario_actual()
    ip = obtener_ip_actual()

    if user and user.is_authenticated:
        perfil = Perfil.objects.filter(user=user).first()
        nombre_usuario = f"{user.first_name} {user.last_name}".strip() or user.username
        cargo = "Administrador General" if user.is_superuser else (perfil.get_jerarquia_display() if perfil else "Sin cargo")
        clinica_final = clinica or (perfil.clinica if perfil else None)
    else:
        user = None
        nombre_usuario = "Sistema / Registro"
        cargo = "Automático"
        clinica_final = clinica

    RegistroAuditoria.objects.create(
        usuario=user,
        usuario_nombre=nombre_usuario,
        cargo_usuario=cargo,
        clinica=clinica_final,
        operacion=operacion,
        tabla_afectada=modulo,
        registro_id=str(registro_id) if registro_id else '',
        detalle=detalle,
        ip_origen=ip
    )


@receiver(pre_save)
def capturar_estado_anterior(sender, instance, **kwargs):
    if sender not in MODELOS_AUDITADOS or not instance.pk:
        return
    anterior = sender.objects.filter(pk=instance.pk).first()
    if not anterior:
        return

    cambios = []
    for field in sender._meta.fields:
        if field.name in CAMPOS_IGNORADOS:
            continue
        val_ant = getattr(anterior, field.attname)
        val_nuevo = getattr(instance, field.attname)
        if val_ant != val_nuevo:
            etiqueta = ETIQUETAS_CAMPOS.get(field.name, field.verbose_name.capitalize())
            txt_ant = _formatear_valor(anterior, field, val_ant)
            txt_nuevo = _formatear_valor(instance, field, val_nuevo)
            cambios.append(f"{etiqueta}: {txt_ant} → {txt_nuevo}")

    instance._cambios_detectados = cambios


@receiver(post_save)
def auditar_guardado(sender, instance, created, **kwargs):
    if sender not in MODELOS_AUDITADOS:
        return

    nombre_modelo = sender.__name__
    modulo = NOMBRES_MODULOS.get(nombre_modelo, nombre_modelo)
    clinica_obj = _obtener_clinica_instancia(instance)

    if created:
        if nombre_modelo == 'Perfil':
            return
        if nombre_modelo == 'Producto':
            detalle = f"Nuevo insumo '{instance.nombre}' ({instance.codigo}) — Stock inicial: {instance.stock_actual}, Mínimo: {instance.stock_minimo}"
        elif nombre_modelo == 'MovimientoInventario':
            detalle = f"{instance.get_tipo_movimiento_display()} de {instance.cantidad} un. en '{instance.producto.nombre}' ({instance.producto.codigo})"
        elif nombre_modelo == 'OrdenCompra':
            detalle = f"Nueva orden {instance.numero_orden} para proveedor '{instance.proveedor}'"
        elif nombre_modelo == 'Clinica':
            detalle = f"Nueva sede clínica '{instance.nombre}'"
        elif nombre_modelo == 'User':
            nombre_u = f"{instance.first_name} {instance.last_name}".strip() or instance.username
            detalle = f"Nueva cuenta de usuario '{nombre_u}' ({instance.email or instance.username})"
        else:
            detalle = f"Nuevo registro creado: {instance}"

        _grabar_bitacora('INSERT', modulo, detalle, clinica=clinica_obj, registro_id=instance.pk)
    else:
        cambios = getattr(instance, '_cambios_detectados', [])
        if cambios:
            resumen_cambios = " | ".join(cambios)
            identificador = f"'{instance}'"
            if nombre_modelo == 'Perfil':
                nombre_u = f"{instance.user.first_name} {instance.user.last_name}".strip() or instance.user.username
                identificador = f"Usuario '{nombre_u}'"
            elif nombre_modelo == 'User':
                nombre_u = f"{instance.first_name} {instance.last_name}".strip() or instance.username
                identificador = f"Cuenta '{nombre_u}'"

            detalle = f"En {identificador}: {resumen_cambios}"
            _grabar_bitacora('UPDATE', modulo, detalle, clinica=clinica_obj, registro_id=instance.pk)


@receiver(post_delete)
def auditar_eliminacion(sender, instance, **kwargs):
    if sender not in MODELOS_AUDITADOS:
        return
    # Ignorar registros dependientes borrados automáticamente en cascada al eliminar un usuario o producto
    if sender.__name__ in ('Perfil', 'MovimientoInventario', 'OrdenCompra'):
        return

    nombre_modelo = sender.__name__
    modulo = NOMBRES_MODULOS.get(nombre_modelo, nombre_modelo)
    clinica_obj = _obtener_clinica_instancia(instance)

    if nombre_modelo == 'User':
        nombre_u = f"{instance.first_name} {instance.last_name}".strip() or instance.username
        detalle = f"Eliminación permanente del usuario '{nombre_u}' ({instance.email or instance.username})"
    else:
        detalle = f"Eliminación de registro: {instance}"

    _grabar_bitacora('DELETE', modulo, detalle, clinica=clinica_obj, registro_id=instance.pk)