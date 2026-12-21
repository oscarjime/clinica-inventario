from django.urls import path
from . import views

urlpatterns = [
    path('', views.bienvenida, name='bienvenida'),
    path('registro/', views.registrar_usuario, name='registrar_usuario'),
    path('login/', views.iniciar_sesion, name='iniciar_sesion'),
    path('logout/', views.cerrar_sesion, name='cerrar_sesion'),
    path('panel/', views.panel, name='panel'),
    path('panel-admin/', views.panel_admin, name='panel_admin'),
    path('productos/', views.productos, name='productos'),
    path('movimientos/', views.movimientos, name='movimientos'),
    path('ordenes-compra/', views.ordenes_compra, name='ordenes_compra'),
    path('reportes/', views.reportes, name='reportes'),
    path('auditoria/', views.auditoria, name='auditoria'),
    path('ordenes/', views.ordenes_compra, name='ordenes_compra'),
    path('ordenes/<int:orden_id>/word/', views.descargar_orden_word, name='descargar_orden_word'),
]