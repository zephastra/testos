import {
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
export async function loadMarket(): Promise<Market | undefined> {
  try {
    const raw = localStorage.getItem(key);
    if (!raw || raw.length > 1100000) return;
    const value = JSON.parse(raw);
    const index = await directory(value.index);
    const bundles = await Promise.all(
      index.packages.map((p, i) => published(value.bundles[i], p)),
    );
    return { index, bundles };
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
    const cache = await loadMarket();
    if (cache) ensure(
      index.sequence > cache.index.sequence || index.signature === cache.index.signature,
      "Stale index",
    );
    const bundles = await Promise.all(
      index.packages.map(async (p) => {
        const existing = cache?.bundles.find(
          (b) => b.manifest.id === p.id && b.manifest.version === p.version,
        );
        if (existing) {
          ensure(existing.sha256 === p.sha256, "Version changed");
          return existing;
        }
        return published(await json(packagePath(p), abort.signal), p);
      }),
    );
    const commit = async () => {
      const raw = localStorage.getItem(key);
      const old = await loadMarket();
      if (old) {
        ensure(
          index.sequence > old.index.sequence ||
            index.signature === old.index.signature,
          "Stale index",
        );
        for (const p of index.packages)
          ensure(
            !old.index.packages.some(
              (q) =>
                q.id === p.id &&
                q.version === p.version &&
                p.sha256 !== q.sha256,
            ),
            "Version changed",
          );
      }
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
