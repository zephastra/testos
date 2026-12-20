import { translate as tr } from "@testos/i18n";
import type { Step } from "@testos/platform/workflow";

export const initialLoad = {
  users: 1,
  seconds: 5,
  p95: 500,
  errors: 0,
  contains: "",
};
export function quickSummary(n: Step) {
  const q = n.quick!;
  return `GET ${n.url} · ${q.users} VU × ${q.seconds}s · 2xx + “${q.contains}” · P95 < ${q.p95} ms · ${tr("失败率")} ≤ ${q.errors}%`;
}
export function quickGap(n: Step) {
  const q = n.quick!;
  if (!Number.isInteger(q.users) || q.users<1 || q.users>5)
    return tr("本机快速测量支持 1–5 个并发用户。更高负载请使用团队性能回归，并选择已批准的场景。");
  let url;
  try {
    url = new URL(n.url);
  } catch {}
  if (
    !url ||
    !/^http:\/\/127\.0\.0\.1:[1-9]\d{3,4}(?:\/[\w-][\w./-]*|\/)?$/.test(
      n.url,
    ) ||
    Number(url.port) < 1024 ||
    url.pathname.length > 160 ||
    url.pathname.includes("//") ||
    (url.href !== n.url && url.href !== n.url + "/")
  )
    return tr("请填写本机地址及端口 1024–65535");
  if (!/^[\p{L}\p{N}_ .-]{1,60}$/u.test(q.contains) || !q.contains.trim())
    return tr("请填写公开的响应关键字");
  if (
    ![q.seconds, q.p95, q.errors].every(Number.isInteger) ||
    q.seconds < 3 ||
    q.seconds > 30 ||
    q.p95 < 1 ||
    q.p95 > 60000 ||
    q.errors < 0 ||
    q.errors > 99
  )
    return tr("请核对并发、时长和验收范围");
  return "";
}
export function QuickSettings({
  node,
  patch,
}: {
  node: Step;
  patch: (change: Partial<Step>) => void;
}) {
  const q = node.quick!;
  return (
    <div className="wf-quick">
      <small>
        {tr("只读 GET · 每轮间隔 1 秒 · 不跟随跳转。请确认本机服务允许测试。")}
      </small>
      <label>
        {tr("本机网址")}
        <input
          data-missing={!node.url}
          placeholder="http://127.0.0.1:8080/orders"
          value={node.url}
          onChange={(e) => patch({ url: e.target.value.trim() })}
        />
      </label>
      <label>
        {tr("响应关键字")}
        <input
          data-missing={!!node.url && !q.contains}
          placeholder="ready"
          maxLength={60}
          value={q.contains}
          onChange={(e) => patch({ quick: { ...q, contains: e.target.value } })}
        />
      </label>
      <div>
        {(
          [
            ["users", "并发用户", 1, 5],
            ["seconds", "持续秒数", 3, 30],
            ["p95", "P95 上限 (ms)", 1, 60000],
            ["errors", "失败率上限 (%)", 0, 99],
          ] as const
        ).map(([key, label, min, max]) => (
          <label key={key}>
            {tr(label)}
            <input
              type="number"
              min={min}
              max={max}
              value={q[key] === -1 ? "" : q[key]}
              onChange={(e) =>
                patch({
                  quick: {
                    ...q,
                    [key]: e.target.value === "" ? -1 : Number(e.target.value),
                  },
                })
              }
            />
            <small>
              {min} – {max}
            </small>
          </label>
        ))}
      </div>
      <small>
        {tr(
          "仅供本机测量，不批准发布。每名用户须有采样，总样本至少为并发数的两倍。",
        )}
      </small>
    </div>
  );
}
