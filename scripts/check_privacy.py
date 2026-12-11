#!/usr/bin/env python3
"""
CI gate: falla si data/*.json contiene patrones prohibidos en este repo público.

La salida identifica archivo, nombre del patrón y número de línea del
hallazgo, pero NUNCA el texto que hizo fallar: el log de GitHub Actions
es público.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

# Whitelist de dominios públicos permitidos. Mantener en sincronía con
# PUBLIC_APP_DOMAINS en scripts/build_public_data.py. Ojo: NO se bloquea
# "*.yggdra.cl" en general; frig.yggdra.cl es un dominio público válido.
PUBLIC_HOSTS = frozenset(
    {
        "frig.yggdra.cl",
        "cauce.smartapr.cl",
        "90dias.habitofirme.app",
    }
)

# Patrones exactos pedidos + dominios internos de API/staging / intranets.
# Formato: (nombre_del_patrón, regex, hosts_permitidos | None)
# El tercer elemento permite eximir de un patrón a los hosts de la whitelist
# (p. ej. frig.yggdra.cl en el patrón "host-interno").
PATTERNS: list[tuple[str, re.Pattern[str], frozenset[str] | None]] = [
    ("IP", re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), None),
    ("@", re.compile(r"@"), None),
    ("token", re.compile(r"token", re.I), None),
    ("secret", re.compile(r"secret", re.I), None),
    ("api/apps", re.compile(r"api/apps", re.I), None),
    ("src/", re.compile(r"src/", re.I), None),
    ("agents-api.*", re.compile(r"agents-api\.", re.I), None),
    ("api.smarthydro.app", re.compile(r"api\.smarthydro\.app", re.I), None),
    ("intranet", re.compile(r"intranet", re.I), None),
    ("agenciapatagoniachile", re.compile(r"agenciapatagoniachile", re.I), None),
    # --- Categorías agregadas tras la revisión de privacidad. ---
    # Rutas de API con verbo HTTP. Los verbos van en MAYÚSCULAS (notación
    # HTTP, no prosa) para minimizar falsos positivos.
    (
        "ruta-api-verb",
        re.compile(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+/?[A-Za-z0-9_]"),
        None,
    ),
    # Fragmentos concretos de rutas internas ya vistas en fugas publicadas.
    (
        "ruta-interna",
        re.compile(r"/(?:messages/inbox|panel/config|ai-agents/)"),
        None,
    ),
    # Infraestructura y entornos internos. Ojo: la palabra española
    # "producción" NO se bloquea; el patrón es la forma inglesa "production".
    (
        "infra",
        re.compile(r"\b(?:nginx|daphne|staging|production)\b", re.I),
        None,
    ),
    # FTP propio (cubre "ftp.yggdra.cl" y "FTP" suelto en prosa).
    ("ftp", re.compile(r"\bftp\b", re.I), None),
    # Subdominios de yggdra.cl, salvo los dominios públicos de la whitelist.
    (
        "host-interno",
        re.compile(r"\b[a-z0-9-]+\.yggdra\.cl\b", re.I),
        PUBLIC_HOSTS,
    ),
    # Nombres propios ya detectados en fugas publicadas.
    ("nombre-persona", re.compile(r"\bMarce\b"), None),
    ("nombre-cliente", re.compile(r"\b(?:Macanuo|Sercotec)\b", re.I), None),
    # "Maní" solo en mayúscula: el ingrediente en minúscula (recetas) no
    # debe bloquear el deploy.
    ("nombre-cliente-mani", re.compile(r"\bManí\b"), None),
    ("sucursal-cliente", re.compile(r"\b(?:Uchanas|Michillan)\b", re.I), None),
]


def main() -> int:
    if not DATA.is_dir():
        print("No existe data/", file=sys.stderr)
        return 1

    files = sorted(DATA.glob("*.json"))
    if not files:
        print("No hay JSON en data/", file=sys.stderr)
        return 1

    failures: list[tuple[str, int, str]] = []
    for path in files:
        raw = path.read_text(encoding="utf-8")
        try:
            json.loads(raw)
        except json.JSONDecodeError as e:
            print(f"JSON inválido en {path}: {e}", file=sys.stderr)
            return 1
        rel = str(path.relative_to(ROOT))
        for name, pattern, allow in PATTERNS:
            for m in pattern.finditer(raw):
                # Whitelist: hosts públicos permitidos no se marcan.
                if allow is not None and m.group(0).lower() in allow:
                    continue
                line = raw.count("\n", 0, m.start()) + 1
                failures.append((rel, line, name))

    if failures:
        unique = list(dict.fromkeys(failures))
        print(f"PRIVACY GATE FAILED ({len(unique)} hallazgos):\n", file=sys.stderr)
        for rel, line, name in unique:
            # Sin contexto del texto: el log de Actions es público.
            print(f"  - {rel}:{line} patrón «{name}»", file=sys.stderr)
        return 1

    print(f"Privacy OK ({len(files)} archivos).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
