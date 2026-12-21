from django.contrib import admin
from .models import Clinica, Perfil, Categoria, Producto, MovimientoInventario, OrdenCompra

@admin.register(Clinica)
class ClinicaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'rut', 'telefono_contacto', 'fecha_registro')

@admin.register(Perfil)
class PerfilAdmin(admin.ModelAdmin):
    list_display = ('user', 'clinica', 'jerarquia', 'telefono')
    list_filter = ('clinica', 'jerarquia')
    search_fields = ('user__username', 'user__first_name', 'user__last_name')

@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'clinica', 'categoria', 'stock_actual', 'stock_minimo', 'activo')
    list_filter = ('clinica', 'categoria', 'activo')
    search_fields = ('codigo', 'nombre')

@admin.register(MovimientoInventario)
class MovimientoInventarioAdmin(admin.ModelAdmin):
    list_display = ('producto', 'tipo_movimiento', 'cantidad', 'numero_lote', 'fecha_vencimiento', 'usuario')

@admin.register(OrdenCompra)
class OrdenCompraAdmin(admin.ModelAdmin):
    list_display = ('numero_orden', 'clinica', 'proveedor', 'estado', 'fecha_emision')

admin.site.register(Categoria)