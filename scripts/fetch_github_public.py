#!/usr/bin/env python3
"""
Refresca data/github.public.json SOLO para repos del inventario Yggdra
(data/projects.json) que sean públicos.

- Alcance: aplicaciones que consumen Yggdra (o migran a él) + yggdra-web.
- Repos privados: no se consultan commits; quedan solo con datos del inventario.
- API pública de GitHub; GITHUB_TOKEN opcional (rate limit).
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OWNER = "felipebarraza6"
# Sitio público de la plataforma (relacionado con Yggdra; no es un producto cliente).
PLATFORM_SITE_REPO = f"{OWNER}/yggdra-web"

FORBIDDEN = re.compile(
    r"("
    r"@|"
    r"token|"
    r"secret|"
    r"api/apps|"
    r"src/|"
    r"agents-api\.|"
    r"api\.smarthydro\.app|"
    r"intranet|"
    r"agenciapatagoniachile|"
    r"\b\d{1,3}(?:\.\d{1,3}){3}\b"
    r")",
    re.I,
)

# Whitelist de dominios públicos permitidos. Mantener en sincronía con
# PUBLIC_APP_DOMAINS en scripts/build_public_data.py: frig.yggdra.cl es
# público y válido; no se redacta.
PUBLIC_HOSTS = frozenset(
    {
        "frig.yggdra.cl",
        "cauce.smartapr.cl",
        "90dias.habitofirme.app",
    }
)

HOST_RE = re.compile(r"\b[a-z0-9-]+\.yggdra\.cl\b", re.I)

# Redacción de las mismas categorías que detecta scripts/check_privacy.py.
# Se sustituye por un marcador neutro; nunca se deja texto cortado a medias.
REDACTIONS: list[tuple[re.Pattern[str], str]] = [
    # Rutas de API con verbo HTTP (mayúsculas: notación HTTP).
    (
        re.compile(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+/?[A-Za-z0-9_][A-Za-z0-9_./-]*"),
        "[ruta interna]",
    ),
    # Infraestructura y entornos internos.
    (re.compile(r"\b(?:nginx|daphne|staging|production)\b", re.I), "[infra]"),
    # FTP (el host yggdra.cl se resuelve antes, contra la whitelist).
    (re.compile(r"\bftp\b", re.I), "[infra]"),
    # Nombres propios ya detectados en fugas.
    (re.compile(r"\bMarce\b"), "[nombre]"),
    (re.compile(r"\b(?:Macanuo|Sercotec)\b", re.I), "[cliente]"),
    (re.compile(r"\bManí\b"), "[cliente]"),
    (re.compile(r"\b(?:Uchanas|Michillan)\b", re.I), "[sucursal]"),
]

# Resumen que quedó solo con marcadores tras la redacción: no se publica.
MARKERS_ONLY_RE = re.compile(
    r"^(?:\s|\[(?:ruta interna|infra|host|nombre|cliente|sucursal)\])*$"
)


def _redact_host(match: re.Match[str]) -> str:
    """Redacta hosts de yggdra.cl salvo los dominios públicos permitidos."""
    if match.group(0).lower() in PUBLIC_HOSTS:
        return match.group(0)
    return "[host]"


class ApiError(RuntimeError):
    """Error de API o de red que debe abortar la sincronización.

    Se distingue de «el repo no existe / es privado» (que se omite): un
    rate-limit (403), un token inválido (401), un 5xx o un fallo de red no
    deben convertirse en un archivo vacío publicado.
    """


def api_get(url: str, token: str | None) -> object | None:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "yggdra-web-public-sync",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            # Repo ausente o privado: GitHub responde 404. Se omite, no es
            # un error de la API.
            return None
        if exc.code in (401, 403):
            raise ApiError(
                f"GitHub API {exc.code} en {url} (rate limit o token inválido)"
            ) from exc
        raise ApiError(f"GitHub API {exc.code} en {url}") from exc
    except json.JSONDecodeError as exc:
        raise ApiError(f"Respuesta inválida de GitHub en {url}: {exc}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ApiError(f"Error de red consultando {url}: {exc}") from exc


def clean_text(value: str | None) -> str | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if not text or FORBIDDEN.search(text):
        return None
    text = re.sub(r"https?://\S+", "", text)
    # Hosts primero: "ftp.yggdra.cl" debe resolverse contra la whitelist.
    text = HOST_RE.sub(_redact_host, text)
    for pattern, marker in REDACTIONS:
        text = pattern.sub(marker, text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    # No publicar resúmenes vacíos ni que quedaron solo con marcadores.
    if not text or MARKERS_ONLY_RE.match(text):
        return None
    return text


def inventory_repos() -> list[str]:
    """Lista full_name (owner/name) desde projects.json; sin inventar repos ajenos."""
    path = DATA / "projects.json"
    if not path.exists():
        print("Falta data/projects.json", file=sys.stderr)
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("projects") or []
    out: list[str] = []
    seen: set[str] = set()
    for p in items:
        if not isinstance(p, dict):
            continue
        repo = p.get("repo")
        if not isinstance(repo, str):
            # Fallback estable: owner/<id> solo si id es slug seguro
            pid = p.get("id")
            if isinstance(pid, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", pid):
                repo = f"{OWNER}/{pid}"
            else:
                continue
        repo = repo.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            continue
        # Solo repos del owner de la plataforma
        if not repo.startswith(f"{OWNER}/"):
            continue
        if repo not in seen:
            seen.add(repo)
            out.append(repo)
    if PLATFORM_SITE_REPO not in seen:
        out.append(PLATFORM_SITE_REPO)
    return out


def recent_commits(full_name: str, token: str | None, limit: int = 30) -> list[dict]:
    """Hasta `limit` commits públicos, paginando de a 30."""
    out: list[dict] = []
    # La paginación de GitHub no garantiza un orden estable entre páginas,
    # así que se deduplica por sha (o por date+summary si falta el sha) para
    # no publicar el mismo commit dos veces.
    seen: set[str] = set()
    page = 1
    while len(out) < limit and page <= 3:
        per = min(30, limit - len(out))
        raw = api_get(
            f"https://api.github.com/repos/{full_name}/commits?per_page={per}&page={page}",
            token,
        )
        if not isinstance(raw, list) or not raw:
            break
        for item in raw:
            commit = item.get("commit") or {}
            msg = (commit.get("message") or "").split("\n", 1)[0]
            summary = clean_text(msg)
            if not summary:
                continue
            summary = re.sub(
                r"^(feat|fix|ci|cd|chore|docs|refactor|perf|test)(\([^)]+\))?:\s*",
                "",
                summary,
                flags=re.I,
            )
            summary = re.sub(r"\s*\(#\d+\)\s*$", "", summary).strip()
            if summary:
                summary = summary[0].upper() + summary[1:]
            date = ((commit.get("author") or {}).get("date") or "")[:10]
            if not date:
                continue
            # No publicar resúmenes que quedaron vacíos tras la limpieza.
            if not summary:
                continue
            key = (item.get("sha") or "") or f"{date}\x00{summary}"
            if key in seen:
                continue
            seen.add(key)
            out.append({"date": date, "summary": summary})
            if len(out) >= limit:
                break
        if len(raw) < per:
            break
        page += 1
    return out


def fetch_public_repo(full_name: str, token: str | None) -> dict | None:
    meta = api_get(f"https://api.github.com/repos/{full_name}", token)
    if not isinstance(meta, dict):
        return None
    if meta.get("private"):
        # Privado: no publicar actividad GitHub; el inventario ya cubre la ficha.
        return None
    name = meta.get("name") or full_name.split("/")[-1]
    created = meta.get("created_at")
    updated = meta.get("updated_at")
    pushed = meta.get("pushed_at")
    return {
        "name": name,
        "fullName": meta.get("full_name") or full_name,
        "description": clean_text(meta.get("description")),
        "language": meta.get("language"),
        "createdAt": created,
        "updatedAt": updated,
        "pushedAt": pushed,
        "commits": recent_commits(full_name, token),
    }


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    targets = inventory_repos()
    if not targets:
        print("Inventario vacío: nada que sincronizar", file=sys.stderr)
        return 1

    selected: list[dict] = []
    skipped_private_or_missing = 0
    for full in targets:
        try:
            entry = fetch_public_repo(full, token)
        except ApiError as exc:
            # Error de API o de red (401/403/5xx/fallo de red): abortar con
            # error SIN escribir el archivo. No es «el repo no existe».
            print(f"ERROR: la API falló; no se escribe el archivo. {exc}", file=sys.stderr)
            return 2
        except Exception as exc:  # noqa: BLE001
            print(f"Aviso: no se pudo leer {full}: {exc}", file=sys.stderr)
            skipped_private_or_missing += 1
            continue
        if entry is None:
            skipped_private_or_missing += 1
            continue
        selected.append(entry)

    if not selected:
        # Nunca publicar una lista vacía: sería la pérdida total del archivo.
        print(
            "ERROR: no se obtuvo ningún repo público; no se escribe el archivo.",
            file=sys.stderr,
        )
        return 3

    payload = {
        "version": 1,
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedNote": (
            "Actividad pública solo de repos del inventario Yggdra. "
            "Repos privados no se listan aquí."
        ),
        "scope": "inventory-only",
        "repos": selected,
    }

    out = DATA / "github.public.json"
    # Regla de seguridad: si el archivo ya publicado contiene repos y el
    # payload nuevo trae MENOS, no se sobrescribe. Evita publicar la pérdida
    # total o parcial de data/github.public.json por rate-limit o fallos
    # parciales de la API. Se aborta con error explicativo.
    if out.exists():
        try:
            previous = json.loads(out.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            previous = None
        prev_repos = previous.get("repos") if isinstance(previous, dict) else None
        if isinstance(prev_repos, list) and prev_repos and len(prev_repos) > len(selected):
            print(
                f"ERROR: {out.name} ya publica {len(prev_repos)} repos y la "
                f"sincronización obtuvo {len(selected)}; no se sobrescribe.",
                file=sys.stderr,
            )
            return 4

    DATA.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wrote {out} ({len(selected)} públicos; "
        f"{skipped_private_or_missing} omitidos/privados/ausentes de {len(targets)} del inventario)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
