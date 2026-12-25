"use client";
import { useState } from "react";
import { Globe, ScanLine, MousePointerClick, FileText, ArrowDownRight } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import type { TourRow } from "@testos/platform/ui-tour";

const stages = ["navigate", "layout", "controls", "report"];
const reasons: Record<string,string> = {
  missing_surface:"未取得初始界面状态",
  state_mismatch:"状态记录缺失或操作后未恢复",
  result_unavailable:"观察目标缺失、已变化或数值格式不明确",
  blocked_interaction: "试操作发出的请求已拦截",
  prior_step: "前一步未通过，已跳过",
  amount_already_visible: "操作前已显示预期金额，无法判断变化",
  blocked_origin: "跨来源请求已拦截",
  blocked_path: "资源路径未获批准",
  blocked_method: "非 GET 请求已拦截",
  blocked_navigation: "额外导航已拦截",
  blocked_redirect: "重定向已拦截",
  disabled: "控件已禁用",
  precondition: "控件初始状态不满足操作条件",
  approval_or_oracle_required: "需确认操作范围或预期结果",
  navigation_or_snapshot: "页面导航或采集未完成",
  unstable_pixels: "连续截图不一致",
  control_changed: "控件已变化，需要重新确认",
  browser_or_run_unavailable: "浏览器或执行环境不可用",
  restore_failed: "交互后未能恢复初始状态",
  interaction_incomplete: "交互未完成",
  frames_not_explored: "未检查嵌入页面",
  pending_requests: "仍有请求未结束",
  controls_truncated: "控件过多，部分未记录",
  no_image: "未采集到截图",
  nested_controls_not_verified: "未检查嵌套控件",
};
export function explain(reason: string) {
  if (reason.startsWith("unreached:")) return tr("未到达页面") + " " + reason.split(":")[1];
  if (reason.startsWith("blocked_")) return tr(reasons[reason] ?? "请求被拦截");
  return tr(reasons[reason] ?? reason);
}

const resourceTypes: Record<string,string> = {
  script: "脚本", stylesheet: "样式表", image: "图片", document: "文档", font: "字体",
  xhr: "XHR", fetch: "Fetch",
};

export function gapText(gap: TourRow) {
  const counts = Object.entries(gap.resources ?? {}).map(([kind, count]) =>
    tr(resourceTypes[kind] ?? "其他") + " × " + count
  );
  return [explain(gap.reason), ...counts].join(" · ");
}

const controlNames: Record<string,string> = {
  number:"数字边界",length:"文本长度边界",range:"拖动滑块",tab:"切换选项卡",
  text:"文本框", textarea:"多行文本框", search:"搜索框", email:"邮箱框",
  checkbox:"复选框", select:"下拉框", button:"按钮",
};

export const recoveryNote = "仅限可信本机网站。试操作时拦截网络请求，不提交表单。每个交互页面会重新加载一次以核对初始状态。";

export const relationNames:Record<string,string>={changed:"内容变化",increase:"数值增加",decrease:"数值减少",equals:"变为指定值",delta:"变化量等于"};
export function actionLabel(a: TourRow) {
  if (!a.kind) return a.path+" · "+a.test_id+(a.dialog_id?" → "+a.dialog_id:"");
  const name = a.path+" · #"+(a.ordinal+1)+" "+tr(controlNames[a.kind]??a.kind);
  return name+" · "+(a.kind==="button"
    ? tr("点击")+" × "+a.repeat+" · "+tr(a.expect==="disabled"?"最终禁用":"页面变化")+
      (a.cents?" · "+tr("新出现金额")+" "+(a.cents/100).toFixed(2):"")+
      (a.watch?" · "+tr("结果区域")+" #"+(a.watch.slot+1)+" "+tr(relationNames[a.watch.relation])+" "+(a.watch.value??""):"")
    : tr("试填或切换并还原"));
}

export function interaction(check: TourRow) {
  if(check.reason) return explain(check.reason);
  if(check.expected){
    const a=check.actual;
    const facts=[tr("已操作")+" "+a.completed+"/"+check.expected.repeat];
    if(check.expected.watch) facts.push(tr(a.matched===true?"满足预期":a.matched===false?"未满足预期":"未判定"));
    if(typeof a.changed==="boolean") facts.push(tr(a.changed?"状态已变化":"状态未变化"));
    if(typeof a.disabled==="boolean") facts.push(tr(a.disabled?"已禁用":"仍可用"));
    if(typeof a.amount_visible==="boolean") facts.push(tr(a.amount_visible?"金额已出现":"未见预期金额"));
    if(typeof a.valid==="boolean") facts.push(tr(a.valid?"合法值已接受":"合法值未接受"));
    if(typeof a.restored==="boolean") facts.push(tr(a.restored?"已还原":"还原失败"));
    return facts.join(" · ");
  }
  if (check.result === "PASS") return tr("已打开并恢复初始状态");
  if (check.result === "FAIL") {
    if (check.opened === false) return tr("未能打开控件");
    if (check.opened && check.closed === false) return tr("已打开，但未恢复初始状态");
    return tr("交互失败");
  }
  return tr(check.executed ? "已执行，结果未判定" : "未确认执行");
}

function failures(node: TourRow): TourRow[] {
  return node.state.checks?.filter((check: TourRow) => check.result === "FAIL") ?? [];
}

function environment(key: string) {
  const [engine, view, theme] = key.split("-");
  return [engine, tr(view === "mobile" ? "窄屏" : "桌面"), tr(theme === "dark" ? "暗色" : "浅色")].join(" · ");
}

export function TourFlow({plan, result, live, pending, locate}: {
  plan: TourRow;
  result?: TourRow;
  live?: TourRow;
  pending?: boolean;
  locate?: (key: string) => void;
}) {
  useLocale();
  const [selected, select] = useState(-1);
  const cov = result?.coverage;
  const current = stages.indexOf(live?.stage);
  const nodes: TourRow[] = result?.runs.flatMap((r: TourRow) => r.nodes) ?? [];
  const missing: TourRow[] = result?.cases.filter((c: TourRow) => c.result === "UNTESTED") ?? [];
  const totals = new Map<string, number>();
  for (const item of missing) totals.set(item.reason, (totals.get(item.reason) ?? 0) + 1);
  const actions: TourRow[] = plan.toggles;
  const labels = [
    tr(plan.pages.length > 1 || result ? "允许访问页面" : "打开入口页"), tr("检查页面加载与布局"),
    tr(actions.length ? "验证控件交互" : "仅发现控件"), tr("生成测试报告"),
  ];
  const icons = [Globe, ScanLine, MousePointerClick, FileText];
  const scope = [
    plan.origin + plan.pages[0] || tr("请填写本机网址"),
    [tr("桌面"), plan.views.includes("mobile") && tr("追加窄屏"), plan.themes.includes("dark") && tr("追加暗色")].filter(Boolean).join(" · "),
    actions.length ? tr("允许执行操作") + " × " + actions.length : tr("不点击按钮，不提交表单"),
    tr(plan.pixels ? "保存截图" : "不保存截图"),
  ];
  const summary = cov ? [
    tr("已加载页面") + " " + cov.loaded + "/" + cov.registered,
    tr("检查发现") + " " + result!.findings.filter((f: TourRow) => !["UI-009","UI-010","UI-016","UI-017"].includes(f.rule)).length,
    tr("交互失败") + " " + cov.failed + " · " + tr("未判定") + " " + Math.max(0, cov.discovered - cov.verified),
    tr("采集缺口") + " " + result!.gaps.length,
  ] : scope;
  const relevant = nodes.filter(n => {
    if (selected === 0) return true;
    if (selected === 1) return result?.findings.some((f: TourRow) => f.key === n.key && !["UI-009","UI-010","UI-016","UI-017"].includes(f.rule));
    if (selected === 2) return n.state.total || n.state.checks?.length;
    return n.sha256 || n.gaps.length;
  });
  if (selected === 2) relevant.sort((a,b) => failures(b).length - failures(a).length);
  return <section className="tour-plan" aria-label={tr("工作流")}>
    <strong>{tr("工作流")} · {tr(result ? "本次运行结果" : pending ? "执行中" : "本次计划")}</strong>
    <ol>
      {labels.map((label,i) => {
        const Icon = icons[i];
        return <li key={i} data-live={current === i} data-failed={i === 2 && cov?.failed > 0}>
          <button type="button" aria-expanded={selected === i}
            onClick={() => select(selected === i ? -1 : i)}>
            <Icon size={17}/><b>{label}</b>
            <span>{current === i ? tr("执行中") : summary[i]}</span>
          </button>
        </li>;
      })}
    </ol>
    {pending && <p role="status">{live?.profile
      ? [live.profile, plan.pages[live.page], tr("已访问") + " " + live.visited + "/" + live.total].join(" · ")
      : tr(current === 3 ? "生成测试报告" : "准备隔离浏览器")}</p>}
    {selected >= 0 && <div className="tour-detail">
      {selected === 0 && <>{scope[0]}<p>{tr("允许访问页面")} · {plan.pages.join(" · ") || "—"}</p></>}
      {selected === 1 && <>{scope[1]}<p>{tr("允许加载资源")} · {plan.assets.join(" · ") || "—"}</p>
        <p>{tr("检查页面加载、资源异常、遮挡和横向溢出。")}</p></>}
      {selected === 2 && <>{scope[2]}
        {actions.map((a,i) => <p key={i}>{actionLabel(a)}</p>)}
        {cov && <p>{tr("已验证控件")} {cov.verified}/{cov.discovered} · {tr("交互失败")} {cov.failed}</p>}
        {Array.from(totals, ([reason,n]) => <p key={reason}>{explain(reason)} × {n}</p>)}
      </>}
      {selected === 3 && <>{scope[3]}<p>{tr("仅在单独确认后发送截图给模型。")}</p>
        {result?.gaps.map((g: TourRow,i: number) => <p key={i}>{g.key} · {gapText(g)}</p>)}</>}
      {result && !relevant.length && <p>{tr("没有可定位的页面证据")}</p>}
      {relevant.map(n => {
        const failed = selected === 2 ? failures(n) : [];
        return <button className="tour-jump" key={n.key} data-failed={failed.length > 0}
          onClick={() => locate?.(n.key)}>
          <ArrowDownRight size={15}/>
          {failed.length ? tr("查看失败证据") : tr("定位证据")} · {plan.pages[n.page]} · {environment(n.key)}
          {failed.length > 0 && " · " + failed.map(interaction).join(" / ")}
        </button>;
      })}
    </div>}
    <small>{tr(result ? "点击步骤查看范围与对应证据。" : "不验证登录、订单写入或性能。新增页面和操作需要再次确认。")}</small>
  </section>;
}
