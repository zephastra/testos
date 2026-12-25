import mark from "./testos.svg";

// Next emits an asset URL, while esbuild embeds the mark for offline use.
function markUrl(asset: string | { src: string }) {
  return typeof asset === "string" ? asset : asset.src;
}

export function Brand({ size = 28 }: { size?: number }) {
  return (
    <>
      <img className="testos-mark" src={markUrl(mark)} width={size} height={size} alt="" />
      <strong>TestOS</strong>
    </>
  );
}
