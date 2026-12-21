import os
import sys
import django
from datetime import timedelta
from django.utils import timezone

# Configurar entorno Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nombre_proyecto.settings')
try:
    django.setup()
except Exception:
    # Detectar automáticamente la carpeta del proyecto si tiene otro nombre
    for carpeta in os.listdir('.'):
        if os.path.isfile(os.path.join(carpeta, 'settings.py')):
            os.environ['DJANGO_SETTINGS_MODULE'] = f'{carpeta}.settings'
            django.setup()
            break

from django.contrib.auth.models import User
from nombre_aplicacion.models import (
    Clinica, Categoria, Producto, MovimientoInventario, OrdenCompra, RegistroAuditoria
)

def poblar():
    print("Iniciando carga masiva de 100 insumos odontológicos (50 por clínica)...")

    # 1. Limpiar datos operativos previos (conservando Usuarios y Perfiles)
    MovimientoInventario.objects.all().delete()
    OrdenCompra.objects.all().delete()
    Producto.objects.all().delete()
    Categoria.objects.all().delete()

    # 2. Asegurar existencia de ambas clínicas
    clinica_maro, _ = Clinica.objects.get_or_create(
        nombre="Clínica Maro",
        defaults={
            "rut": "76.543.210-8",
            "direccion": "Av. Alemania 0845, Temuco",
            "telefono_contacto": "452314567"
        }
    )
    clinica_diente, _ = Clinica.objects.get_or_create(
        nombre="Clínica Diente Feliz",
        defaults={
            "rut": "77.123.456-K",
            "direccion": "Av. Caupolicán 1240, Temuco",
            "telefono_contacto": "452987654"
        }
    )

    # 3. Categorías Odontológicas Reales
    nombres_categorias = [
        "Protección Personal (EPP)",
        "Esterilización y Desinfección",
        "Anestesia e Inyectables",
        "Operatoria y Resinas",
        "Endodoncia",
        "Cirugía y Suturas",
        "Material Desechable",
        "Impresión y Laboratorio",
        "Radiología e Imagen",
        "Profilaxis y Prevención",
    ]
    categorias = {nombre: Categoria.objects.create(nombre=nombre) for nombre in nombres_categorias}

    hoy = timezone.now().date()
    usuario_ref = User.objects.filter(is_superuser=True).first() or User.objects.first()

    # 4. Catálogo maestro de 50 insumos odontológicos reales
    # Formato: (Nombre, Categoría, Unidad, Stock_Maro, Min_Maro, Dias_Venc_Maro, Stock_Diente, Min_Diente, Dias_Venc_Diente, Descripción)
    catalogo_base = [
        ("Guantes de Nitrilo sin Polvo Talla S", "Protección Personal (EPP)", "Caja", 35, 10, 540, 28, 10, 500, "Caja x 100 unidades, grado médico hipoalergénico."),
        ("Guantes de Nitrilo sin Polvo Talla M", "Protección Personal (EPP)", "Caja", 8, 12, 480, 42, 12, 600, "Caja x 100 unidades, textura micro-rugosa en dedos."),
        ("Guantes de Nitrilo sin Polvo Talla L", "Protección Personal (EPP)", "Caja", 18, 8, 520, 5, 8, 490, "Caja x 100 unidades, alta resistencia a punción."),
        ("Mascarillas Quirúrgicas Triple Pliegue", "Protección Personal (EPP)", "Caja", 45, 15, 700, 38, 15, 680, "Caja x 50 unidades con filtro bacteriano BFE 99%."),
        ("Pecheras Desechables Impermeables", "Protección Personal (EPP)", "Paquete", 22, 8, None, 19, 8, None, "Paquete x 50 unidades de polietileno azul."),
        ("Gorros Clínicos Desechables Tipo Oruga", "Protección Personal (EPP)", "Paquete", 14, 5, None, 16, 5, None, "Paquete x 100 unidades con elástico doble."),
        ("Lentes de Protección Transparentes Anti-Empañante", "Protección Personal (EPP)", "Unidad", 12, 4, None, 10, 4, None, "Policarbonato con protección lateral UV."),
        ("Delantal Quirúrgico Estéril Desechable", "Protección Personal (EPP)", "Unidad", 25, 10, 620, 7, 10, 610, "Tela SMS 45g con puños elasticados."),

        ("Rollos Mixtos para Esterilización 100mm x 200m", "Esterilización y Desinfección", "Unidad", 10, 4, 730, 8, 4, 730, "Papel grado médico con indicador químico vapor/EO."),
        ("Rollos Mixtos para Esterilización 150mm x 200m", "Esterilización y Desinfección", "Unidad", 9, 4, 730, 11, 4, 730, "Papel grado médico laminado para instrumental."),
        ("Bolsas Autosellantes Esterilización 90x230mm", "Esterilización y Desinfección", "Caja", 16, 6, 700, 4, 6, 690, "Caja x 200 bolsas con cinta adhesiva integrada."),
        ("Clorhexidina Gluconato 2% Solución Tópica 1L", "Esterilización y Desinfección", "Frasco", 12, 5, 320, 3, 5, 290, "Antiséptico clínico preoperatorio."),
        ("Alcohol Gel Antiséptico 70% Dispensador 1L", "Esterilización y Desinfección", "Frasco", 20, 6, 400, 18, 6, 410, "Con válvula dosificadora y glicerina humectante."),
        ("Detergente Enzimático Multienzimático 1L", "Esterilización y Desinfección", "Frasco", 11, 4, 365, 9, 4, 350, "Para limpieza ultrasónica y manual de instrumental."),
        ("Toallas Desinfectantes de Superficies Clínicas", "Esterilización y Desinfección", "Frasco", 24, 8, 250, 19, 8, 240, "Bote x 160 toallas de amonio cuaternario."),
        ("Test Biológico para Autoclave Vapor", "Esterilización y Desinfección", "Caja", 4, 2, 180, 3, 2, 175, "Caja x 25 viales de control microbiológico."),

        ("Lidocaína 2% con Epinefrina 1:100.000 Carpule", "Anestesia e Inyectables", "Caja", 15, 6, 210, 18, 6, 230, "Caja x 50 tubos de vidrio siliconado."),
        ("Mepivacaína 3% Sin Vasoconstrictor Carpule", "Anestesia e Inyectables", "Caja", 9, 4, 190, 3, 4, 160, "Caja x 50 tubos para pacientes con contraindicación."),
        ("Articaína 4% con Epinefrina 1:100.000 Carpule", "Anestesia e Inyectables", "Caja", 14, 5, 270, 12, 5, 260, "Caja x 50 tubos de alta difusión ósea."),
        ("Anestesia Tópica Benzocaína 20% Gel 30g", "Anestesia e Inyectables", "Frasco", 8, 3, 310, 7, 3, 300, "Sabor menta/frutilla para mucosa oral."),
        ("Aguja Carpule Dental Corta 30G", "Anestesia e Inyectables", "Caja", 4, 8, 800, 19, 8, 820, "Caja x 100 agujas estériles siliconadas."),
        ("Aguja Carpule Dental Larga 27G", "Anestesia e Inyectables", "Caja", 13, 5, 810, 11, 5, 800, "Caja x 100 agujas para bloqueo troncular."),
        ("Jeringa Desechable 5ml con Aguja 21G", "Anestesia e Inyectables", "Caja", 10, 4, 900, 9, 4, 900, "Caja x 100 unidades estériles Luer Lock."),

        ("Resina Compuesta Fotopolimerizable Tono A2", "Operatoria y Resinas", "Tubo", 14, 5, 420, 11, 5, 400, "Jeringa 4g nanohíbrida para restauración estética."),
        ("Resina Compuesta Fotopolimerizable Tono A3", "Operatoria y Resinas", "Tubo", 12, 5, 410, 4, 5, 380, "Jeringa 4g nanohíbrida universal."),
        ("Resina Compuesta Fotopolimerizable Tono A1", "Operatoria y Resinas", "Tubo", 10, 4, 430, 9, 4, 415, "Jeringa 4g tonos claros y blanqueamientos."),
        ("Resina Fluida (Flow) Tono A2", "Operatoria y Resinas", "Tubo", 9, 4, 390, 8, 4, 370, "Jeringa 2g con puntas aplicadoras incluidas."),
        ("Adhesivo Dental Universal Fotopolimerizable 5ml", "Operatoria y Resinas", "Frasco", 6, 3, 280, 2, 3, 250, "Monocomponente autograbante y grabado total."),
        ("Ácido Grabador Ortofosfórico 37% Gel", "Operatoria y Resinas", "Tubo", 18, 6, 510, 15, 6, 500, "Jeringa 3ml azul de alta visibilidad."),
        ("Ionómero de Vidrio Restaurador Polvo/Líquido", "Operatoria y Resinas", "Caja", 7, 3, 450, 6, 3, 440, "Kit restauración y base cavitaria radiopaca."),
        ("Cemento de Ionómero para Cementación", "Operatoria y Resinas", "Caja", 5, 2, 460, 5, 2, 455, "Para coronas, puentes y bandas ortodóncicas."),

        ("Hipoclorito de Sodio 5.25% Irrigación 1L", "Endodoncia", "Frasco", 11, 4, 150, 9, 4, 145, "Solución irrigadora estabilizada para conductos."),
        ("EDTA 17% Solución Quelante 100ml", "Endodoncia", "Frasco", 6, 2, 340, 5, 2, 330, "Para remoción de barrillo dentinario."),
        ("Limas K-File Acero Inoxidable 25mm (15-40)", "Endodoncia", "Caja", 15, 5, None, 12, 5, None, "Blíster x 6 limas surtidas 1ra serie."),
        ("Conos de Gutapercha 1ra Serie (15-40)", "Endodoncia", "Caja", 14, 5, 900, 11, 5, 900, "Caja x 120 puntas calibradas ISO."),
        ("Conos de Papel Absorbente Estéril (15-40)", "Endodoncia", "Caja", 16, 6, 850, 14, 6, 850, "Caja x 200 puntas altamente absorbentes."),
        ("Cemento Sellador Endodóntico Resinoso", "Endodoncia", "Caja", 4, 2, 310, 3, 2, 295, "Pasta doble jeringa libre de eugenol."),

        ("Sutura Seda Negra Trenzada 3/0 con Aguja", "Cirugía y Suturas", "Caja", 9, 4, 720, 3, 4, 700, "Caja x 12 sobres estériles aguja reverso cortante."),
        ("Sutura Ácido Poliglicólico Reabsorbible 4/0", "Cirugía y Suturas", "Caja", 7, 3, 680, 6, 3, 670, "Caja x 12 sobres reabsorción en 60-90 días."),
        ("Hojas de Bisturí Estériles N° 15", "Cirugía y Suturas", "Caja", 11, 4, 950, 10, 4, 940, "Caja x 100 hojas de acero al carbono."),
        ("Esponja Hemostática de Colágeno Reabsorbible", "Cirugía y Suturas", "Caja", 8, 3, 520, 7, 3, 510, "Caja x 24 cubos estériles post-extracción."),
        ("Suero Fisiológico 0.9% Matraz 500ml", "Cirugía y Suturas", "Frasco", 26, 10, 380, 8, 10, 360, "Estéril para irrigación quirúrgica."),

        ("Gasa Estéril Tejida 7.5 x 7.5 cm (Sobre x 5)", "Material Desechable", "Paquete", 120, 40, 760, 95, 40, 750, "Algodón 100% hidrófilo, 8 pliegues."),
        ("Tórulas de Algodón Dental N° 2", "Material Desechable", "Paquete", 28, 10, None, 24, 10, None, "Bolsa x 1000 rollos de algodón absorbente."),
        ("Eyectores de Saliva Desechables", "Material Desechable", "Paquete", 32, 12, None, 9, 12, None, "Bolsa x 100 unidades flexibles con punta suave."),
        ("Vasos Plásticos Desechables 180cc", "Material Desechable", "Paquete", 40, 15, None, 35, 15, None, "Manga x 100 vasos para enjuague paciente."),
        ("Baberos Dentales Impermeables Desechables", "Material Desechable", "Paquete", 25, 10, None, 22, 10, None, "Paquete x 125 hojas 2 capas papel + 1 polietileno."),

        ("Alginato Cromático para Impresión 454g", "Impresión y Laboratorio", "Paquete", 12, 4, 330, 10, 4, 320, "Fraguado rápido libre de polvo, sabor menta."),
        ("Silicona por Condensación Masilla + Catalizador", "Impresión y Laboratorio", "Caja", 6, 2, 410, 5, 2, 400, "Kit laboratorio de alta precisión dimensional."),
        ("Pasta Profiláctica Sin Flúor / Con Flúor 50g", "Profilaxis y Prevención", "Frasco", 15, 5, 480, 13, 5, 470, "Grano medio para limpieza y pulido coronario."),
    ]

    # 5. Insertar los 50 insumos en Clínica Maro (CMA-001..050) y 50 en Clínica Diente Feliz (CDF-001..050)
    for idx, item in enumerate(catalogo_base, start=1):
        (
            nombre, cat_nombre, unidad,
            stock_m, min_m, dias_m,
            stock_d, min_d, dias_d,
            descripcion
        ) = item

        cat_obj = categorias[cat_nombre]
        venc_m = (hoy + timedelta(days=dias_m)) if dias_m else None
        venc_d = (hoy + timedelta(days=dias_d)) if dias_d else None

        # Producto en Clínica Maro
        prod_maro = Producto.objects.create(
            clinica=clinica_maro,
            categoria=cat_obj,
            codigo=f"CMA-{idx:03d}",
            nombre=nombre,
            unidad_medida=unidad,
            stock_actual=stock_m,
            stock_minimo=min_m,
            fecha_vencimiento=venc_m,
            descripcion=descripcion,
            activo=True
        )
        MovimientoInventario.objects.create(
            producto=prod_maro,
            tipo_movimiento='INGRESO',
            cantidad=stock_m,
            fecha_vencimiento=venc_m,
            motivo='Carga inicial de inventario Clínica Maro',
            usuario=usuario_ref
        )

        # Producto en Clínica Diente Feliz
        prod_diente = Producto.objects.create(
            clinica=clinica_diente,
            categoria=cat_obj,
            codigo=f"CDF-{idx:03d}",
            nombre=nombre,
            unidad_medida=unidad,
            stock_actual=stock_d,
            stock_minimo=min_d,
            fecha_vencimiento=venc_d,
            descripcion=descripcion,
            activo=True
        )
        MovimientoInventario.objects.create(
            producto=prod_diente,
            tipo_movimiento='INGRESO',
            cantidad=stock_d,
            fecha_vencimiento=venc_d,
            motivo='Carga inicial de inventario Clínica Diente Feliz',
            usuario=usuario_ref
        )

    # 6. Crear Órdenes de Compra de ejemplo para ambas clínicas
    OrdenCompra.objects.create(
        clinica=clinica_maro,
        numero_orden="OC-202611-001",
        proveedor="Dental Chile S.A.",
        estado="PENDIENTE",
        observaciones="Reposición urgente de Guantes Nitrilo Talla M y Agujas Carpule 30G.",
        creada_por=usuario_ref
    )
    OrdenCompra.objects.create(
        clinica=clinica_maro,
        numero_orden="OC-202611-002",
        proveedor="Insumos Médicos Araucanía",
        estado="ENVIADA",
        observaciones="Pedido mensual de esterilización y test biológicos.",
        creada_por=usuario_ref
    )
    OrdenCompra.objects.create(
        clinica=clinica_diente,
        numero_orden="OC-202611-003",
        proveedor="3M / Distribuidora Odontológica Sur",
        estado="PENDIENTE",
        observaciones="Reposición de Adhesivo Universal, Resina A3 y Clorhexidina 2%.",
        creada_por=usuario_ref
    )
    OrdenCompra.objects.create(
        clinica=clinica_diente,
        numero_orden="OC-202611-004",
        proveedor="Dental Chile S.A.",
        estado="RECIBIDA",
        observaciones="Pedido de anestesia local y suturas quirúrgicas.",
        creada_por=usuario_ref
    )

    # 7. Vaciar por completo la tabla de Auditoría para que parta en 0 registros
    RegistroAuditoria.objects.all().delete()

    print(f"Listo: {Producto.objects.count()} productos creados (50 CMA + 50 CDF).")
    print(f"Movimientos iniciales: {MovimientoInventario.objects.count()} | Órdenes: {OrdenCompra.objects.count()}")
    print(f"Registros de Auditoría: {RegistroAuditoria.objects.count()} (en cero).")

if __name__ == '__main__':
    poblar()