from utils.functions import build_role_blueprint

from .ADS import ads_bp
from .APPS import apps_bp
from .REGS import regs_bp

grad_secretery_bp = build_role_blueprint('grad_secretery', __name__, ads_bp, apps_bp, regs_bp)
