from django.apps import AppConfig


class SubscriptionsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api.subscriptions'
    verbose_name = 'Subscriptions'
    
    def ready(self):
        """Import signals when app is ready"""
        import api.subscriptions.signals