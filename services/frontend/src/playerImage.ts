// The big picture on a player card. Tried in order:
// 1. NHL's in-game action photo (taken on the ice);
// 2. a freely licensed photo from Wikimedia Commons, found through the player's NHL id on
//    Wikidata (property P3522), credited with its author and licence;
// 3. the NHL headshot, which the card shows large on a team-colour backdrop.
import { useEffect, useState } from "react";
import { actionShotUrl, stripHtml } from "./cards";

export interface Credit {
  author: string;
  license: string;
  url: string;
}
export interface CardImage {
  kind: "action" | "commons" | "headshot" | "none";
  src: string | null;
  credit?: Credit;
}

const cache = new Map<number, Promise<CardImage>>();

function loads(src: string): Promise<boolean> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img.naturalWidth > 0);
    img.onerror = () => resolve(false);
    img.src = src;
  });
}

async function commonsPhoto(playerId: number): Promise<CardImage | null> {
  const sparql = `SELECT ?img WHERE { ?p wdt:P3522 "${playerId}" ; wdt:P18 ?img } LIMIT 1`;
  const wd = await fetch(`https://query.wikidata.org/sparql?format=json&query=${encodeURIComponent(sparql)}`, {
    headers: { Accept: "application/sparql-results+json" },
  });
  if (!wd.ok) return null;
  const file: string | undefined = (await wd.json())?.results?.bindings?.[0]?.img?.value;
  if (!file) return null;
  const title = `File:${decodeURIComponent(file.split("/").pop() ?? "")}`;
  const qs = new URLSearchParams({
    action: "query", titles: title, prop: "imageinfo", iiprop: "url|extmetadata", iiurlwidth: "900",
    format: "json", origin: "*",
  });
  const info = await fetch(`https://commons.wikimedia.org/w/api.php?${qs}`);
  if (!info.ok) return null;
  const pages = (await info.json())?.query?.pages ?? {};
  const ii = (Object.values(pages)[0] as { imageinfo?: Record<string, any>[] } | undefined)?.imageinfo?.[0];
  const license = ii?.extmetadata?.LicenseShortName?.value;
  if (!ii?.thumburl || !license) return null; // no licence on record: do not use it
  return {
    kind: "commons",
    src: ii.thumburl,
    credit: {
      author: stripHtml(ii.extmetadata?.Artist?.value) || "Unknown author",
      license: stripHtml(license),
      url: ii.descriptionurl,
    },
  };
}

async function resolve(playerId: number, headshot: string | null): Promise<CardImage> {
  const action = actionShotUrl(playerId);
  if (await loads(action)) return { kind: "action", src: action };
  try {
    const c = await commonsPhoto(playerId);
    if (c && (await loads(c.src!))) return c;
  } catch {
    /* Wikidata or Commons unreachable: fall through to the headshot */
  }
  if (headshot && (await loads(headshot))) return { kind: "headshot", src: headshot };
  return { kind: "none", src: null };
}

/** The card picture; looked up only once `enabled` (cards near the one in view). */
export function useCardImage(playerId: number, headshot: string | null, enabled = true): CardImage | null {
  const [img, setImg] = useState<CardImage | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    let p = cache.get(playerId);
    if (!p) {
      p = resolve(playerId, headshot);
      cache.set(playerId, p);
    }
    p.then((r) => alive && setImg(r));
    return () => {
      alive = false;
    };
  }, [playerId, headshot, enabled]);
  return img;
}
