from django.apps import AppConfig


class NombreAplicacionConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'nombre_aplicacion'

    def ready(self):
        import nombre_aplicacion.signals