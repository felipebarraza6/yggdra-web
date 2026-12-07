// Modos de la portada: id interno, ruta compartible y metadatos para compartir cada uno por separado.
export type HeroModeId = "clean" | "color" | "engineer";

export const MODE_SLUG: Record<HeroModeId, string> = {
  clean: "void",
  color: "sustentabilidad",
  engineer: "datos",
};

export const MODE_META: Record<HeroModeId, { title: string; description: string }> = {
  clean: {
    title: "VOID — YARQ",
    description:
      "VOID: el punto de partida de YARQ. Una superficie en calma donde la infraestructura digital se prepara para construir el futuro.",
  },
  color: {
    title: "Sustentabilidad — YARQ",
    description:
      "Mejorar es demostrable: energía, agua, aire y mar medidos desde una línea base y demostrados con datos abiertos para comunidades, organizaciones y personas.",
  },
  engineer: {
    title: "Datos — YARQ",
    description:
      "La capa de datos de YARQ: cada sensor, lectura y decisión de la plataforma visibles, trazables y listos para operar todos los días.",
  },
};

export function modeFromSlug(slug: string): HeroModeId | null {
  const hit = (Object.keys(MODE_SLUG) as HeroModeId[]).find((k) => MODE_SLUG[k] === slug);
  return hit ?? null;
}
