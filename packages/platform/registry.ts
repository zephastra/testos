import {
  catalogChanges,
  directory,
  published,
  packagePath,
  ensure,
  maxBytes,
  type Directory,
  type Published,
} from "./extension-sdk";

export type Market = { index: Directory; bundles: Published[] };
const key = "testos.market.1";
const base = "https://testos.zephastra.com/registry/";
async function json(path: string, signal: AbortSignal) {
  const res = await fetch(base + path, {
    signal,
    redirect: "error",
    credentials: "omit",
    referrerPolicy: "no-referrer",
    cache: "no-store",
  });
  ensure(
    res.ok &&
      res.body &&
      res.headers.get("content-type")?.split(";")[0] === "application/json",
  );
  const reader = res.body.getReader(),
    buf = new Uint8Array(maxBytes);
  let offset = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      ensure(offset + value.length <= maxBytes);
      buf.set(value, offset);
      offset += value.length;
    }
  } finally {
    await reader.cancel();
  }
  return JSON.parse(
    new TextDecoder("utf-8", { fatal: true }).decode(buf.subarray(0, offset)),
  );
}
// A damaged download must not erase the last verified catalog sequence.
async function cached(raw: string | null) {
  if (raw === null) return;
  ensure(raw.length > 0 && raw.length <= 1100000, "Invalid cached index");
  const value = JSON.parse(raw);
  const index = await directory(value.index);
  const bundles: unknown[] = Array.isArray(value.bundles) ? value.bundles : [];
  return { index, bundles };
}
export async function loadMarket(): Promise<Market | undefined> {
  try {
    const data = await cached(localStorage.getItem(key));
    if (!data) return;
    const bundles = await Promise.all(
      data.index.packages.map((p, i) => published(data.bundles[i], p)),
    );
    return { index: data.index, bundles };
  } catch {
    return;
  }
}
export async function refreshMarket(): Promise<Market> {
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 15000);
  try {
    const index = await directory(await json("index.json", abort.signal));
    // Reuse only packages whose publisher signature and catalog binding were verified.
    const cache = await cached(localStorage.getItem(key));
    if (cache) catalogChanges(cache.index, index);
    const bundles = await Promise.all(
      index.packages.map(async (p) => {
        if (cache) {
          const i = cache.index.packages.findIndex(
            (b) => b.id === p.id && b.version === p.version,
          );
          if (i >= 0) {
            try {
              return await published(cache.bundles[i], p);
            } catch {
              // Fetch only the damaged package and verify against the new entry.
            }
          }
        }
        return published(await json(packagePath(p), abort.signal), p);
      }),
    );
    const commit = async () => {
      const raw = localStorage.getItem(key);
      const old = await cached(raw);
      if (old) catalogChanges(old.index, index);
      ensure(!abort.signal.aborted && raw === localStorage.getItem(key));
      const encoded = JSON.stringify({ index, bundles });
      ensure(encoded.length <= 1100000, "Catalog too large");
      if (raw !== encoded) localStorage.setItem(key, encoded);
    };
    if (navigator.locks)
      await navigator.locks.request(key, { signal: abort.signal }, commit);
    else await commit();
    return { index, bundles };
  } finally {
    clearTimeout(timeout);
    abort.abort();
  }
}
