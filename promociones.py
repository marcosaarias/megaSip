from flask import request, render_template, Blueprint, current_app
from sistemas import login_requerido
from promociones_reader import load_branch, PromotionReadError

promociones_bp = Blueprint("promociones", __name__, url_prefix="/promociones")

@promociones_bp.route("/", methods=["GET", "POST"])
@login_requerido("compras")
def index():
    rows, warnings, error = [], [], None
    branch = request.form.get("sucursal", "").strip().upper() if request.method == "POST" else ""
    if request.method == "POST":
        try:
            rows, warnings = load_branch(branch)
        except PromotionReadError as exc:
            error = str(exc)
            current_app.logger.warning("Promociones: consulta fallida para %s", branch if len(branch) <= 4 else "invalida")
        except Exception as exc:
            error = "No se pudieron procesar los archivos de promociones de esta sucursal. Contacte a Sistemas."
            current_app.logger.error("Promociones: error de procesamiento (%s)", type(exc).__name__)
    return render_template("promociones.html", rows=rows, error=error, warnings=warnings,
                           sucursal=branch, consulted=request.method == "POST")
