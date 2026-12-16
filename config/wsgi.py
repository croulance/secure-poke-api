from django.core.wsgi import get_wsgi_application

# No default settings module on purpose: each container must say which API it runs
# (DJANGO_SETTINGS_MODULE=config.settings.access or config.settings.pokedex).
application = get_wsgi_application()
