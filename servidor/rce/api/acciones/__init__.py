"""Un módulo por familia de acciones de la pantalla (2a = arranque.py, …). Se importan todos al cargar el paquete,
así una familia nueva se suma creando su módulo, sin tocar el despachador ni esta lista."""
import importlib
import pkgutil

for _modulo in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{_modulo.name}")
