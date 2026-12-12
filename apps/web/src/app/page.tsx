"use client";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, ArrowUpRight, Layers, GitPullRequest, ScanLine, Workflow, Check, Copy, RotateCcw, CircleX, CircleCheck } from "lucide-react";
import { useAuth } from "@/components/providers";
import { useLocale } from "@/lib/i18n";
import ui from "./landing.module.css";

const repo="https://github.com/zephastra/testos";
const setup="git clone https://github.com/zephastra/testos.git\ncd testos\nuv sync --all-packages\nuv run testos start";
const samples=[9999,10000,10001];
export default function Landing() {
    const {session}=useAuth();
    const {locale,setLocale}=useLocale();
    const en=locale==="en-US";
    const t=(zh:string,english:string)=>en?english:zh;
    const [fixed,fix]=useState(false);
    const [copy,setCopy]=useState("");
    const checks=samples.map(value=>({value,expected:value>10000?10:0,actual:(fixed?value>10000:value>=10000)?10:0}));
    const passed=checks.filter(c=>c.expected===c.actual).length;
    const steps=[
        [GitPullRequest,t("从改动找到风险","Trace the change"),t("输入 GitHub PR 编号，查看哪些需求受影响，哪些文件还没有关联测试。","Enter a GitHub PR number to find affected requirements and files with no mapped checks.")],
        [ScanLine,t("独立定义预期","Define the expected result"),t("从已确认的业务规则生成验收草稿。开发代码和现有测试不会进入这次模型输入。","Draft cases from a confirmed criterion. Implementation code and existing tests stay out of the prompt.")],
        [Workflow,t("用证据决定下一步","Review the evidence"),t("用 Playwright 回放流程，用 k6 测量性能。检查失败时，回到原始步骤、指标和截图。","Replay flows with Playwright and measure performance with k6. Inspect the failed steps, metrics and screenshots.")],
    ] as const;
    return <main className={ui.site} lang={en?"en":"zh-CN"}>
        <header className={ui.nav}>
            <a href="#top" className={ui.brand}><Layers size={26}/>TestOS</a>
            <nav><a href="#workflow">{t("工作原理","Workflow")}</a><a href="#start">{t("快速开始","Quick start")}</a><a href={repo}>GitHub ↗</a></nav>
            <button aria-label={t("切换到英文","Switch to Chinese")} onClick={()=>setLocale(en?"zh-CN":"en-US")}>{en?"中文":"EN"}</button>
            <Link className={ui.login} href={session?"/console":"/login"}>{session?t("进入工作台","Workspace"):t("登录","Sign in")} <ArrowUpRight size={15}/></Link>
        </header>
        <div id="top" className={ui.hero}>
            <section>
                <div className={ui.kicker}><i/> OPEN SOURCE &nbsp; / &nbsp; MIT</div>
                <h1>{t("AI 写代码。","AI builds.")}<br/><span>{t("TestOS 验证。","TestOS verifies.")}</span></h1>
                <p>{t("从业务规则出发，独立验证每次代码变更。找到漏测的边界，复现失败，带着证据做发布决策。","Verify AI-generated changes against your business rules. Catch missed edge cases, replay failures and review the evidence before you ship.")}</p>
                <div className={ui.actions}><a href="#start">{t("在本地开始","Start locally")}<ArrowRight size={18}/></a><a href={repo}>{t("查看源代码","View on GitHub")}<ArrowUpRight size={17}/></a></div>
            </section>
            <section className={ui.lab} aria-label={t("交互示例","Interactive example")}>
                <div className={ui.bar}><span>◈ &nbsp; {t("交互示例","Interactive example")}</span><code>checkout.py</code></div>
                <div className={ui.inner}>
                    <h2>{t("超过 100 元，优惠 10 元","¥10 off orders over ¥100")}</h2>
                    <p>{t("刚好 100 元，也该优惠吗？","What happens at exactly ¥100?")}</p>
                    <div className={ui.code}><code><b>if</b> amount <em>{fixed?">":">="}</em> 100:</code><code>　discount = <strong>10</strong></code></div>
                    <table><thead><tr><th>{t("订单金额","Order")}</th><th>{t("预期优惠","Expected")}</th><th>{t("实际优惠","Actual")}</th><th>{t("检查","Check")}</th></tr></thead>
                    <tbody>{checks.map(c=><tr key={c.value} className={c.actual!==c.expected?ui.err:""}><td>¥{(c.value/100).toFixed(2)}</td><td>¥{c.expected}</td><td>¥{c.actual}</td><td>{c.expected===c.actual?<CircleCheck aria-label="PASS" size={17}/>:<CircleX aria-label="FAIL" size={17}/>}</td></tr>)}</tbody></table>
                    <div className={ui.result}><span aria-live="polite">{passed}/3 {t("通过","passed")}</span><button onClick={()=>fix(!fixed)}>{fixed?<><RotateCcw size={15}/>{t("重现错误","Reset example")}</>:<>{t("改成 > 再测","Retry with >")}<ArrowRight size={15}/></>}</button></div>
                </div>
            </section>
        </div>
        <section id="workflow" className={ui.workflow}>
            <div className={ui.kicker}>01 &nbsp; / &nbsp; WORKFLOW</div>
            <h2>{t("每个结论，都能追溯到依据。","Trace every verdict to evidence.")}</h2>
            <div className={ui.steps}>{steps.map(([Icon,title,desc])=><article key={title}><Icon size={26}/><h3>{title}</h3><p>{desc}</p></article>)}</div>
        </section>
        <section className={ui.start} id="start">
            <div><div className={ui.kicker}>02 &nbsp; / &nbsp; QUICK START</div>
                <h2>{t("先做一次本地检查","Run a local check")}</h2>
                <p>{t("需要 Git、Python 3.12+ 和 uv。打开本地菜单，确认后运行项目测试。无需账号或模型密钥。","Requires Git, Python 3.12+ and uv. Open the local menu and confirm before running project tests. No account or model key needed.")}</p>
                <a href={repo+(en?"#quick-start":"/blob/main/README.zh-CN.md")}>{t("完整安装说明","Installation guide")} ↗</a>
            </div>
            <div className={ui.commands}><button onClick={async()=>{try{await navigator.clipboard.writeText(setup);setCopy("ok")}catch{setCopy("manual")}}}>{copy==="ok"?<Check size={15}/>:<Copy size={15}/>} {copy==="ok"?t("已复制","Copied"):copy?t("请手动复制","Copy manually"):t("复制","Copy")}</button><pre>{setup}</pre></div>
        </section>
        <footer><span>TestOS · Zephastra · MIT</span><a href={repo+"/issues"}>{t("反馈问题","Report an issue")} ↗</a></footer>
    </main>
}
