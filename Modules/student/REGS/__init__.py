from flask import Blueprint

regs_bp = Blueprint('regs', __name__, url_prefix='/regs')
from . import routes
