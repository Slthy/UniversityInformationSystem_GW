from flask import Blueprint

apps_bp = Blueprint('apps', __name__, url_prefix='/apps')
from . import routes
