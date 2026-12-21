from django.db import models
from django.contrib.auth.models import User


class Clinica(models.Model):
    nombre = models.CharField(max_length=150, unique=True)
    rut = models.CharField(max_length=20, blank=True, null=True)
    direccion = models.CharField(max_length=255, blank=True, null=True)
    telefono_contacto = models.CharField(max_length=20, blank=True, null=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nombre


class Perfil(models.Model):
    JERARQUIAS = (
        (1, 'Administrador General'),
        (2, 'Director / Jefe de Clínica'),
        (3, 'Encargado de Bodega'),
        (4, 'Personal Clínico (Box)'),
        (5, 'Auditor (Solo Lectura)'),
    )

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='perfil')
    clinica = models.ForeignKey(Clinica, on_delete=models.SET_NULL, null=True, blank=True)
    jerarquia = models.IntegerField(choices=JERARQUIAS, default=3)
    telefono = models.CharField(max_length=15, blank=True, null=True)

    def __str__(self):
        return f"{self.user.username} - {self.get_jerarquia_display()}"


class Categoria(models.Model):
    nombre = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    clinica = models.ForeignKey(Clinica, on_delete=models.CASCADE)
    categoria = models.ForeignKey(Categoria, on_delete=models.SET_NULL, null=True, blank=True)
    codigo = models.CharField(max_length=50, unique=True)
    nombre = models.CharField(max_length=150)
    unidad_medida = models.CharField(max_length=50, default='Unidad')
    stock_actual = models.IntegerField(default=0)
    stock_minimo = models.IntegerField(default=10)
    fecha_vencimiento = models.DateField(blank=True, null=True)
    descripcion = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    @property
    def es_stock_critico(self):
        return self.stock_actual <= self.stock_minimo

    def __str__(self):
        return f"[{self.codigo}] {self.nombre}"


class MovimientoInventario(models.Model):
    TIPOS = (
        ('INGRESO', 'Ingreso'),
        ('EGRESO', 'Egreso'),
        ('AJUSTE', 'Ajuste'),
    )

    producto = models.ForeignKey(Producto, on_delete=models.CASCADE)
    tipo_movimiento = models.CharField(max_length=15, choices=TIPOS)
    cantidad = models.IntegerField()
    numero_lote = models.CharField(max_length=50, blank=True, null=True)
    fecha_vencimiento = models.DateField(blank=True, null=True)
    motivo = models.CharField(max_length=255, blank=True, null=True)
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.tipo_movimiento} - {self.producto.nombre} ({self.cantidad})"


class OrdenCompra(models.Model):
    ESTADOS = (
        ('PENDIENTE', 'Pendiente'),
        ('ENVIADA', 'Enviada'),
        ('RECIBIDA', 'Recibida'),
        ('CANCELADA', 'Cancelada'),
    )

    clinica = models.ForeignKey(Clinica, on_delete=models.CASCADE)
    numero_orden = models.CharField(max_length=50, unique=True)
    proveedor = models.CharField(max_length=150)
    observaciones = models.TextField(blank=True, null=True)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE')
    creada_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    fecha_emision = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.numero_orden} - {self.proveedor}"


class RegistroAuditoria(models.Model):
    OPERACIONES = (
        ('INSERT', 'INSERT (Creación)'),
        ('SELECT', 'SELECT (Consulta)'),
        ('UPDATE', 'UPDATE (Modificación)'),
        ('DELETE', 'DELETE (Eliminación)'),
    )

    fecha_hora = models.DateTimeField(auto_now_add=True)
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    usuario_nombre = models.CharField(max_length=150)
    cargo_usuario = models.CharField(max_length=100)
    clinica = models.ForeignKey(Clinica, on_delete=models.SET_NULL, null=True, blank=True)
    operacion = models.CharField(max_length=10, choices=OPERACIONES)
    tabla_afectada = models.CharField(max_length=100)
    registro_id = models.CharField(max_length=50, blank=True, null=True)
    detalle = models.TextField()
    ip_origen = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ['-fecha_hora']

    def __str__(self):
        return f"[{self.operacion}] {self.tabla_afectada} - {self.usuario_nombre}"