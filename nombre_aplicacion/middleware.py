import threading
from .models import RegistroAuditoria, Perfil

_thread_locals = threading.local()


def obtener_usuario_actual():
    return getattr(_thread_locals, 'user', None)


def obtener_ip_actual():
    return getattr(_thread_locals, 'ip', '127.0.0.1')


class AuditoriaSelectMiddleware:
    """
    1. Mantiene el usuario e IP activos durante toda la petición para la auditoría automática.
    2. Registra las consultas realizadas en los módulos del sistema.
    """
    RUTAS_AUDITABLES = {
        '/panel/': ('Panel Principal', 'Consulta del resumen general, alertas de stock y vencimientos'),
        '/panel-admin/': ('Centro de Control General', 'Consulta global de usuarios, sedes e inventario'),
        '/productos/': ('Catálogo de Insumos', 'Consulta del listado y existencias de productos'),
        '/movimientos/': ('Historial de Movimientos', 'Consulta del registro de ingresos, salidas y ajustes'),
        '/ordenes-compra/': ('Órdenes de Compra', 'Consulta del estado de órdenes a proveedores'),
        '/reportes/': ('Reportes de Gestión', 'Consulta de indicadores y balance consolidado'),
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        ip = x_forwarded_for.split(',')[0] if x_forwarded_for else request.META.get('REMOTE_ADDR')

        _thread_locals.user = request.user if request.user.is_authenticated else None
        _thread_locals.ip = ip

        response = self.get_response(request)

        if request.method == 'GET' and request.user.is_authenticated and response.status_code == 200:
            ruta = request.path
            if ruta in self.RUTAS_AUDITABLES:
                modulo, descripcion_consulta = self.RUTAS_AUDITABLES[ruta]
                perfil = Perfil.objects.select_related('clinica').filter(user=request.user).first()
                nombre_completo = f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username
                cargo = "Administrador General" if request.user.is_superuser else (perfil.get_jerarquia_display() if perfil else "Sin cargo")
                clinica_obj = perfil.clinica if perfil else None

                RegistroAuditoria.objects.create(
                    usuario=request.user,
                    usuario_nombre=nombre_completo,
                    cargo_usuario=cargo,
                    clinica=clinica_obj,
                    operacion='SELECT',
                    tabla_afectada=modulo,
                    registro_id='',
                    detalle=descripcion_consulta,
                    ip_origen=ip
                )

        _thread_locals.user = None
        return response