// The big picture on a player card, chosen by `nhl-ingest images` and served by /cards:
// 1. NHL's in-game action photo, when the player has a real one (NHL sends an arena photo
//    for players without one, so the browser cannot tell by itself);
// 2. a freely licensed Wikimedia Commons photo, credited with its author and licence;
// 3. the NHL headshot, which the card shows large on a team-colour backdrop.
import { useEffect, useState } from "react";
import type { PlayerCard } from "./api";

export interface Credit {
  author: string;
  license: string;
  url: string;
}
export interface CardImage {
  kind: "action" | "commons" | "headshot" | "none";
  src: string | null;
  credit?: Credit;
  /** Wider than tall (NHL action shots are 16:9): the card shows it whole. */
  wide?: boolean;
}

const cache = new Map<number, Promise<CardImage>>();

/** Loads the picture; its size, or null if it does not load. */
function loads(src: string): Promise<{ w: number; h: number } | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img.naturalWidth > 0 ? { w: img.naturalWidth, h: img.naturalHeight } : null);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

const isWide = (size: { w: number; h: number }) => size.w > size.h * 1.15;

type ImageFields = Pick<PlayerCard, "player_id" | "headshot_url" | "image_kind" | "image_url" | "image_author" | "image_license" | "image_page_url">;

async function resolve(c: ImageFields): Promise<CardImage> {
  const size = c.image_kind && c.image_url ? await loads(c.image_url) : null;
  if (c.image_kind && c.image_url && size) {
    if (c.image_kind === "commons") {
      return {
        kind: "commons",
        src: c.image_url,
        wide: isWide(size),
        credit: { author: c.image_author ?? "Unknown author", license: c.image_license ?? "", url: c.image_page_url ?? "" },
      };
    }
    return { kind: "action", src: c.image_url, wide: isWide(size) };
  }
  if (c.headshot_url && (await loads(c.headshot_url))) return { kind: "headshot", src: c.headshot_url };
  return { kind: "none", src: null };
}

/** The card picture; looked up only once `enabled` (cards near the one in view). */
export function useCardImage(card: ImageFields, enabled = true): CardImage | null {
  const [img, setImg] = useState<CardImage | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    let p = cache.get(card.player_id);
    if (!p) {
      const id = card.player_id;
      p = resolve(card).then((r) => {
        // A photo that failed to load may be a passing network error: try again next time.
        if ((card.image_url && r.kind !== card.image_kind) || r.kind === "none") cache.delete(id);
        return r;
      });
      cache.set(id, p);
    }
    p.then((r) => alive && setImg(r));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [card.player_id, enabled]);
  return img;
}
