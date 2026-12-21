import {profiles,type Profile} from "@testos/platform/professional";
import { translate as tr } from "@testos/i18n";
import type { Step } from "@testos/platform/workflow";

export const initialLoad = {
  users: 1,
  seconds: 5,
  p95: 500,
  errors: 0,
  contains: "",
};
export const initialProfile = {...initialLoad,p95:0,profile:"steady" as const,segments:1};
export function loadLabel(q:NonNullable<Step["quick"]>){
  return (q.profile?tr(profiles[q.profile])+" · ":"")+q.users+" VU · "+(q.segments&&q.segments>1?q.segments+" × ":"")+q.seconds+"s · "+
    (q.p95>0?"P95 < "+q.p95+" ms":tr("仅观测延迟"));
}
export function quickSummary(n: Step) {
  const q = n.quick!;
  return `GET ${n.url} · ${loadLabel(q)} · 2xx + “${q.contains}” · ${tr("失败率")} ≤ ${q.errors}%`;
}
export function quickGap(n: Step) {
  const q = n.quick!;
  if (!Number.isInteger(q.users) || q.users<1 || q.users>5)
    return tr("本机快速测量支持 1–5 个并发用户。更高负载请使用团队性能回归，并选择已批准的场景。");
  if(q.profile&&["stress","step","spike"].includes(q.profile)&&q.users<2)
    return tr("变动负载至少需要 2 个并发用户");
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
    q.seconds < (q.profile?4:3) ||
    q.seconds > (q.profile==="soak"?1800:30) ||
    q.p95 < (q.profile?0:1) ||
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
      <label>{tr("负载方式")}
        <select value={q.profile||"quick"} onChange={e=>{
          const mode=e.target.value;
          if(mode==="quick"){
            const {profile,segments,...legacy}=q;
            patch({quick:{...legacy,seconds:Math.min(30,q.seconds),p95:q.p95||-1}});
          }else{
            const profile=mode as Profile;
            patch({quick:{...q,profile,errors:0,segments:1,seconds:Math.max(4,Math.min(30,q.seconds)),
              users:Math.max(q.users,["step","stress","spike"].includes(profile)?2:1)}});
          }
        }}>
          {(Object.keys(profiles) as Profile[]).map(p=><option value={p} key={p}>{tr(profiles[p])}</option>)}
          <option value="quick">{tr("快速测量（自定义失败率）")}</option>
        </select>
      </label>
      {q.profile&&<small>{tr("P95 可留空，仅观测延迟。任一响应不符合要求将阻断。")}</small>}
      {q.profile==="soak"&&<label>{tr("观测段数")}
        <select value={q.segments} onChange={e=>patch({quick:{...q,segments:Number(e.target.value)}})}>
          {[1,2,3,4].map(i=><option key={i} value={i}>{i} × {q.seconds}s</option>)}
        </select><small>{tr("每段重启 k6，段间空档不计入观测。")}</small>
      </label>}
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
            ["seconds", q.profile?"峰值持续秒数":"持续秒数", q.profile?4:3, q.profile==="soak"?1800:30],
            ["p95", "P95 上限 (ms)", 1, 60000],
            ["errors", "失败率上限 (%)", 0, 99],
          ] as const
        ).filter(([key])=>!q.profile||key!=="errors").map(([key, label, min, max]) => (
          <label key={key}>
            {tr(label)}
            <input
              type="number"
              min={min}
              max={max}
              value={q[key] === -1 || (q.profile&&key==="p95"&&!q.p95) ? "" : q[key]}
              onChange={(e) =>
                patch({
                  quick: {
                    ...q,
                    [key]: e.target.value === "" ? (key==="p95"&&q.profile?0:-1) : Number(e.target.value),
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
