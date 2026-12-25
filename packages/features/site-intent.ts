export function goalUrl(text: string) {
  const urls = text.match(/(?:https?:\/\/|(?:localhost|127\.0\.0\.1):\d+)[^\s，。！？、；「」“”<>"']*/gi);
  if (urls?.length !== 1) return "";
  const raw = urls[0].replace(/[.,;)]+$/, "");
  return /^https?:/i.test(raw) ? raw : "http://" + raw;
}

export function localEntry(value: string) {
  if (!/^http:\/\/127\.0\.0\.1(?::\d+)?(?:\/[^?#]*)?$/i.test(value) || /[\s\\]/.test(value)) return false;
  try { return new URL(value).port !== "0"; } catch { return false; }
}
