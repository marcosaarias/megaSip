"""Destinatarios de ofertas y correspondencia con las cuentas de Botica."""
import re

FARMACIAS = tuple(f"BO{numero:02d}" for numero in range(1, 7))


def validar_farmacias(codigos):
    if not isinstance(codigos, (list, tuple)):
        raise ValueError("Debe seleccionar al menos una farmacia válida.")
    elegidas = {str(codigo).strip().upper() for codigo in codigos}
    if not elegidas or not elegidas.issubset(FARMACIAS):
        raise ValueError("Seleccione al menos una farmacia entre BO01 y BO06.")
    return [codigo for codigo in FARMACIAS if codigo in elegidas]


def farmacias_del_formulario(form):
    grupo = form.get("grupo_farmacias", "total_empresa")
    if grupo == "total_empresa":
        return grupo, list(FARMACIAS)
    if grupo == "personalizada":
        return grupo, validar_farmacias(form.getlist("farmacias"))
    raise ValueError("Seleccione Total empresa o Selección personalizada.")


def farmacia_del_usuario(usuario):
    match = re.fullmatch(r"botica(0[1-6])", str(usuario or "").strip().lower())
    return f"BO{match[1]}" if match else None
