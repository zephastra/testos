"use client";
import { useState } from "react";
import { ArrowRight, Check, CircleAlert, Activity, RotateCcw } from "lucide-react";
import runs from "./erp-traces.json";
import ui from "./erp.module.css";

type Translate = (zh:string,en:string)=>string;
function stamp(v:number){return v.toFixed(1)+" ms"}
function money(cents:number){return "¥"+(cents/100).toLocaleString("en-US")}
export function ReleaseLab({en}:{en:boolean}){
    const t:Translate=(zh,eng)=>en?eng:zh;
    const [version,setVersion]=useState(1);
    const [tab,open]=useState(0);
    const run=runs[version];
    const ok=run.gate==="PASS";
    const names=[t("同步基线","Baseline"),t("异步改版","Async build"),t("修复复测","Retest")];
    const rows=[
        [t("k6 请求成功","k6 success"), run.load.requests-run.load.failed, run.load.requests],
        [t("库存余量","Stock left"),run.stock,run.expected_stock],
        [t("销售入账","Sales ledger"),money(run.sales),money(run.cash)],
        [t("异常订单","Discrepancies"),run.affected.length,0]
    ] as const;
    const events:Record<string,string>={
        paid:t("支付成功 · ¥99","Payment received · ¥99"),
        queued:t("库存消息入队","Stock job queued"),
        refunded:t("取消并退款 · ¥99","Cancelled and refunded · ¥99"),
        fulfilled:t("扣库存，确认销售","Stock deducted, sale recorded"),
        reversed:t("冲销销售，恢复库存","Sale reversed, stock restored"),
        delivered:t("消费者取出旧消息","Worker receives delayed job"),
        ignored:t("已取消，跳过履约","Cancelled, fulfillment skipped"),
        empty:t("队列已空","Queue empty"),
    };
    return <section className={ui.lab} id="lab" aria-label={t("发布验收回放","Release evidence")}>
        <div className={ui.top}><span><Activity size={16}/> ERP-017</span>
            <span>{t("本地实测回放","Recorded replay")}</span></div>
        <div className={ui.inner}>
            <div className={ui.switcher}>{names.map((n,i)=><button key={n} aria-pressed={version===i} onClick={()=>setVersion(i)}>{n}</button>)}</div>
            <div className={ui.title} aria-live="polite">
                <h2>{ok?t("账实一致","Reconciled"):t("暂缓发布","Hold release")}</h2>
                <span className={ok?ui.green:ui.red}>{ok?<Check size={16}/>:<CircleAlert size={16}/>}{run.gate}</span>
            </div>
            <p>{ok?t("取消订单已全额退款，库存与销售账核对一致。","Refunds, stock and sales reconcile."):
                t("前端显示退款成功，但 "+run.affected.length+" 笔订单仍然扣了库存。",run.affected.length+" refunded orders still consumed stock.")}</p>
            <div className={ui.tabs}>{[t("对账","Ledger"),t("事件链","Trace"),t("版本对比","Versions")].map((n,i)=>
                <button key={n} aria-pressed={tab===i} onClick={()=>open(i)}>{n}</button>)}</div>
            {tab===0?<table><thead><tr><th>{t("核对项","Check")}</th><th>{t("预期","Expected")}</th><th>{t("实际","Observed")}</th></tr></thead>
                <tbody>{rows.map(([label,value,expected])=><tr key={label}><td>{label}</td><td>{expected}</td>
                    <td className={value===expected?ui.green:ui.red}>{value}{value===expected?<Check size={15}/>:<CircleAlert size={15}/>}</td></tr>)}</tbody></table>:
            tab===1?<div className={ui.trace}><small>WEB-01 · {t("同一订单","Same order")}</small>
                {run.trace.map((s,i)=><div key={i} className={!ok&&s.event==="fulfilled"?ui.red:""}><code>+{stamp(s.ms)}</code><span>{events[s.event]}</span></div>)}</div>:
            <table><thead><tr><th>{t("实测指标","Metric")}</th><th>V1</th><th>V2</th><th>V3</th></tr></thead>
                <tbody>
                    <tr><td>P95 (ms)</td>{runs.map(r=><td key={r.stage}>{r.load.p95.toFixed(1)}</td>)}</tr>
                    <tr><td>{t("账差","Gap")}</td>{runs.map(r=><td className={r.difference?ui.red:ui.green} key={r.stage}>{money(r.difference)}</td>)}</tr>
                    <tr><td>{t("异常订单","Errors")}</td>{runs.map(r=><td key={r.stage}>{r.affected.length}</td>)}</tr>
                    <tr><td>{t("数据清理","Cleanup")}</td>{runs.map(r=><td key={r.stage}>{r.cleaned?"OK":"—"}</td>)}</tr>
                </tbody></table>}
            <div className={ui.foot}><span>{t("对账差额","Ledger gap")}<b className={ok?ui.green:ui.red}>{money(run.difference)}</b></span>
            <button onClick={()=>{
                if (tab===0){open(1);return}
                if(version!==2){setVersion(2);open(1);return}
                setVersion(1);open(0)
            }}>{tab===0?t("追踪订单","Trace order"):version===2?t("重看故障","Reset"):t("查看复测","See retest")}{tab!==0&&version===2?<RotateCcw size={15}/>:<ArrowRight size={16}/>}</button></div>
            {tab===2 && <p>{t("P95 为本机单轮 HTTP 请求耗时。修复版更慢，仍需复核性能。","Single local run. The fix raised P95 and needs a performance review.")}</p>}
            <small>{t("每版 4 并发 · 24 笔脚本订单 + 1 笔浏览器订单","Per build · 4 VUs · 24 scripted orders + 1 browser order")}</small>
        </div>
    </section>
}
