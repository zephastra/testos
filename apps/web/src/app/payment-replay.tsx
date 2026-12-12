"use client";

import { useState } from "react";
import { ArrowRight, CircleCheck, CircleX, RotateCcw, Activity } from "lucide-react";
import traces from "./payment-traces.json";
import ui from "./landing.module.css";

export function PaymentReplay({en}: {en:boolean}) {
    const t = (zh:string, english:string) => en ? english : zh;
    const [fixed, setFixed] = useState(false);
    const [index, select] = useState(2);
    const [detail, expand] = useState(false);
    const labels = [
        t("正常支付","Single"),
        t("原样重试","Retry"),
        t("换 ID 重试","New ID"),
        t("多订单交错","Two orders"),
    ];
    const notes = [
        t("订单 A 首次支付，库存应从 10 减到 9。","Order A is paid once. Stock should fall from 10 to 9."),
        t("同一通知原样重发。按通知 ID 去重也能通过。","Same event ID twice. An event-level check passes."),
        t("订单 A 已支付，网关换了通知 ID 再次投递。","The gateway retries order A with a new event ID."),
        t("先处理 A 和 B，再重投 A。两单只应发两次货。","A and B arrive, then A again. Expect two shipments."),
    ];
    const run = fixed ? traces.fixed : traces.original;
    const current = run.cases[index];
    const last = current.steps[current.steps.length-1];
    const passed = run.cases.filter(c=>c.gate==="PASS").length;
    const failed = current.gate==="BLOCK";
    return <section className={ui.lab} aria-label={t("支付回调验收记录","Payment acceptance replay")}>
        <div className={ui.bar}><span><Activity size={16}/> {t("验收回放","Evidence replay")}</span>
            <code>SQLite · {run.source_sha256.slice(0,7)}</code></div>
        <div className={ui.inner}>
            <h2>{t("支付一次，为什么发了两次货？","One payment. Two shipments?")}</h2>
            <p>{t("规则 01 · 同一订单只扣一次库存，只发一次货。","Rule 01 · Deduct stock and ship once per paid order.")}</p>
            <div className={ui.cases} role="group" aria-label={t("选择测试用例","Select case")}>
                {run.cases.map((c,i)=><button key={c.case} aria-pressed={index===i}
                    onClick={()=>select(i)}>{c.gate==="PASS"?<CircleCheck size={13} aria-label="PASS"/>:
                    <CircleX size={13} aria-label="BLOCK" className={ui.danger}/>}{labels[i]}</button>)}
            </div>
            <div aria-live="polite">
                <p>{notes[index]}</p>
                <table>
                    <thead><tr><th>{t("订单 / 通知","Order / Event")}</th><th>{t("响应","ACK")}</th>
                        <th>{t("余量","Stock")}</th><th>{t("发货单","Shipped")}</th></tr></thead>
                    <tbody>{current.steps.map((step,i)=><tr key={i}>
                        <td>{step.order} · {step.event}</td><td>{step.status}</td>
                        <td className={step.stock!==step.expected_stock?ui.err:""}>{step.stock}</td>
                        <td className={step.issues.includes("shipments")?ui.err:""}>{step.shipments.join(" · ")}</td>
                    </tr>)}</tbody>
                </table>
                <div className={failed?ui.failure:ui.success}>
                    <strong>{failed?t("重复履约","Duplicate fulfillment"):t("符合预期","As expected")}</strong>
                    {t("库存","Stock")} {last.stock} / {t("预期","expected")} {last.expected_stock}
                    <span> · </span>{t("发货","Ships")} {last.shipments.length} / {t("预期","expected")} {last.expected_shipments.length}
                </div>
            </div>
            <button className={ui.detail} aria-expanded={detail} onClick={()=>expand(!detail)}>
                {detail?"−":"+"} {t("查看根因与修复差异","Inspect cause and fix")}</button>
            {detail && <div className={ui.diff}>
                <code>− key = event</code><code>+ key = order</code>
                <p>{t("接口每次都返回 200。原版按通知 ID 去重，换 ID 就会再次发货。修复版按订单号去重，用同一组输入复测。","Every reply was 200. A new event ID bypassed deduplication. The fix uses the order ID and replays the same inputs.")}</p>
                <a href="https://github.com/zephastra/testos/tree/main/examples/payment">{t("查看示例源码","View fixtures")} ↗</a>
            </div>}
            <div className={ui.result}>
                <span className={fixed?ui.good:ui.danger}>{fixed?t("可通过","PASS"):t("暂缓发布","BLOCK")} · {passed}/4</span>
                <button onClick={()=>setFixed(!fixed)}>{fixed?<><RotateCcw size={15}/>{t("回看原版","Original")}</>:<>{t("看修复后复测","View retest")}<ArrowRight size={15}/></>}</button>
            </div>
            <small>{t("本地示例实测记录 · 切换版本不会发起支付","Recorded local runs · No live payments")}</small>
        </div>
    </section>;
}
