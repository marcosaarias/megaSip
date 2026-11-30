"""Tipos independientes que comparten la consulta e impresión de Farmacia."""
TIPOS_CENEFA_FARMACIA = {
    "folder": "Folder Farmacia",
    "diarios": "Diarios",
    "nutricia": "Nutricia",
    "competencia": "Ofertas por competencia",
    "interna": "Ofertas internas",
}

TIPOS_OFERTA_FARMACIA = {key: TIPOS_CENEFA_FARMACIA[key] for key in ("competencia", "interna")}
