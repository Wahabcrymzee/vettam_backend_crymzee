import os
from celery import Celery
from django.conf import settings

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "vettamhr.settings")

app = Celery("vettamhr")
app.config_from_object("django.conf:settings", namespace="CELERY")
# Use a lambda so autodiscover is deferred until Django's app registry is ready.
# Calling autodiscover_tasks() with no args at module load time triggers
# apps.get_app_configs() before django.setup() completes → AppRegistryNotReady.
app.autodiscover_tasks(lambda: settings.INSTALLED_APPS)
