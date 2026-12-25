"use client";
import { ReleaseLab } from "./erp-replay";
import { PaymentReplay } from "./payment-replay";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, ArrowUpRight, GitPullRequest, ScanLine, Workflow, Check, Copy } from "lucide-react";
import { Brand } from "@testos/ui/brand";
import { useAuth } from "@/components/providers";
import { useLocale } from "@/lib/i18n";
import ui from "./landing.module.css";

const repo="https://github.com/zephastra/testos";
const setup="git clone https://github.com/zephastra/testos.git\ncd testos\nuv sync --all-packages --extra web\nuv run --no-sync playwright install chromium --only-shell\nuv run --no-sync testos start examples/erp";

export default function Landing() {
    const {session}=useAuth();
    const {locale,setLocale}=useLocale();
    const en=locale==="en-US";
    const t=(zh:string,english:string)=>en?english:zh;
    const [copy,setCopy]=useState("");
    const steps=[
        [GitPullRequest,t("冻结规则和历史缺陷","Pin the regression"),t("ERP-017 要求取消退款后库存恢复，净收款和销售入账归零。三版共用相同规则和订单序列。","ERP-017 requires stock to be restored and both ledgers to net to zero after a refund. Every build gets the same inputs.")],
        [ScanLine,t("按订单号还原现场","Follow one order"),t("Playwright 完成支付和取消，HTTP 释放延迟消息，k6 复测并发路径。用同一订单号核对 Redis 状态和 PostgreSQL 流水。","Playwright pays and cancels. HTTP releases the delayed job. k6 exercises concurrent flows. Order IDs connect Redis and PostgreSQL evidence.")],
        [Workflow,t("修复后还有什么风险？","What remains after the fix?"),t("消费者写入前重新核对订单状态，账差归零。修复版单轮 P95 却升高了，性能仍需复测。临时数据已清理。","Rechecking order state before posting cleared the discrepancy. P95 rose in this run, so performance needs another check. Test data was cleaned up.")],
    ] as const;
    return <main className={ui.site} lang={en?"en":"zh-CN"}>
        <header className={ui.nav}>
            <a href="#top" className={ui.brand}><Brand size={26}/></a>
            <nav><a href="#workflow">{t("工作原理","Workflow")}</a><a href="#start">{t("快速开始","Quick start")}</a><a href={repo}>GitHub ↗</a></nav>
            <button aria-label={t("切换到英文","Switch to Chinese")} onClick={()=>setLocale(en?"zh-CN":"en-US")}>{en?"中文":"EN"}</button>
            <Link className={ui.login} href={session?"/console":"/login"}>{session?t("进入工作台","Workspace"):t("登录","Sign in")} <ArrowUpRight size={15}/></Link>
        </header>
        <div id="top" className={ui.hero}>
            <section>
                <div className={ui.kicker}><i/> OPEN SOURCE &nbsp; / &nbsp; MIT</div>
                <h1>{t("请求全成功。","All requests passed.")}<br/><span>{t("你敢发布吗？","Would you ship?")}</span></h1>
                <p>{t("一次订单服务异步改造，88 次请求全部成功。TestOS 追到退款后的库存消息，查出了 ¥891 的账差。","All 88 requests passed after an order service went async. TestOS traced delayed jobs past the refund and found a ¥891 accounting gap.")}</p>
                <div className={ui.actions}><a href="#start">{t("在本地开始","Start locally")}<ArrowRight size={18}/></a><a href={repo}>{t("查看源代码","View on GitHub")}<ArrowUpRight size={17}/></a></div>
            </section>
            <ReleaseLab en={en}/>
        </div>
        <section id="workflow" className={ui.workflow}>
            <div className={ui.kicker}>01 &nbsp; / &nbsp; WORKFLOW</div>
            <h2>{t("每个结论，都能追溯到依据。","Trace every verdict to evidence.")}</h2>
            <div className={ui.steps}>{steps.map(([Icon,title,desc])=><article key={title}><Icon size={26}/><h3>{title}</h3><p>{desc}</p></article>)}</div>
        </section>
        <section className={ui.more}>
            <a href={repo+"/tree/main/examples/erp"}>{t("查看 ERP 源码与复现步骤","Reproduce the ERP run")} ↗</a>
            <details><summary>{t("另一个案例 · 重复支付通知为什么导致多发货？","Another case · Duplicate payment notifications")}</summary>
                <PaymentReplay en={en}/></details>
        </section>
        <section className={ui.start} id="start">
            <div><div className={ui.kicker}>02 &nbsp; / &nbsp; QUICK START</div>
                <h2>{t("先做一次本地检查","Run a local check")}</h2>
                <p>{t("需要 Git、Python 3.12+ 和 uv。选择 6 验收订单。完整回放另需安装 k6 和 Playwright Chromium，详见示例说明。","Requires Git, Python 3.12+ and uv. Select 6. Install k6 and Playwright Chromium for the ERP run. See the example guide.")}</p>
                <a href={repo+(en?"#quick-start":"/blob/main/README.zh-CN.md")}>{t("完整安装说明","Installation guide")} ↗</a>
            </div>
            <div className={ui.commands}><button onClick={async()=>{try{await navigator.clipboard.writeText(setup);setCopy("ok")}catch{setCopy("manual")}}}>{copy==="ok"?<Check size={15}/>:<Copy size={15}/>} {copy==="ok"?t("已复制","Copied"):copy?t("请手动复制","Copy manually"):t("复制","Copy")}</button><pre>{setup}</pre></div>
        </section>
        <footer><span>TestOS · Zephastra · MIT</span><a href={repo+"/issues"}>{t("反馈问题","Report an issue")} ↗</a></footer>
    </main>
}
