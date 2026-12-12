"use client";
import { IndependentReview } from "@/components/independent-review";
import Link from "next/link";
import { useState } from "react";
import { GitPullRequest, ArrowRight } from "lucide-react";
import { useAuth, hasRole } from "@/components/providers";
import { Badge, ErrorState } from "@/components/ui";
import { request } from "@/lib/api";
import { translate as tr, useLocale } from "@/lib/i18n";

type Test = {
    case: string; status: string; title?: string; regression_id?: string;
    run_id?: string; warnings?: string[]; deployment?:string;
};
type Report = {
    repository: string; base: string; head: string; gate: string; unmapped: string[];
    files: { path: string; previous: string; status: string }[];
    rules: {
        id: string; title: string; criterion: string; source: string; source_version: string;
        owner: string; status: string; files: string[]; tests: Test[];
    }[];
};

const deploymentLabels:Record<string,string>={VERIFIED:"签名和版本匹配",MISMATCH:"部署版本不匹配",INVALID:"证明无效",WRONG_SCOPE:"证明范围不符",NO_INTERVAL:"未覆盖运行时段",MISSING:"缺少证明",UNCONFIGURED:"尚未配置部署证明"};
function Verdict({ value }: { value: string }) {
    const labels: Record<string,string> = {
        BLOCK: "暂缓发布", PASS: "关联检查通过", INCONCLUSIVE: "证据不足",
        NOT_RUN: "此提交未运行", NO_REGRESSION: "缺少当前版本回归",
        NOT_DESIGNED: "缺少当前用例", NEEDS_REVIEW: "等待人工确认",
    };
    return <Badge tone={value === "PASS" ? "success" : value === "BLOCK" ? "danger" : "warning"}>
        {tr(labels[value] ?? value)}
    </Badge>;
}

export function ChangeImpact({ select }: {select: (id: string, head: string) => void}) {
    useLocale();
    const {session} = useAuth();
    const [pull,setPull]=useState(false);
    const [report,setReport] = useState<Report | null>(null);
    const [busy,setBusy] = useState(false);
    const [error,setError] = useState("");
    return <section className="card" style={{marginBottom:24,overflowWrap:"anywhere"}}>
        <div className="card-header">
            <h2><GitPullRequest size={18}/>{tr("变更影响分析")}</h2>
            <Link href="/test-design">{tr("关联需求与代码")}</Link>
        </div>
        <div className="card-body">
            <form onChange={() => {setReport(null);setError("");}} onSubmit={async e => {
                e.preventDefault();
                const data = Object.fromEntries(Array.from(new FormData(e.currentTarget), ([k,v]) => [k,String(v).trim().toLowerCase()]));
                setReport(null); setError(""); setBusy(true);
                try {
                    setReport(await request<Report>("/change-impact", session?.access_token,
                        {method:"POST",body:JSON.stringify(data)}));
                } catch (err) { setError(String(err)); }
                finally { setBusy(false); }
            }}>
                <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(100%,220px),1fr))",gap:12,alignItems:"end"}}>
                    <div className="form-field"><label htmlFor="impact-repo">{tr("GitHub 仓库")}</label>
                        <input id="impact-repo" name="repository" required disabled={busy} placeholder="owner/repo"/></div>
                    <div className="form-field"><label htmlFor="impact-mode">{tr("对比方式")}</label><select id="impact-mode" disabled={busy} value={pull?"pr":"sha"} onChange={e=>setPull(e.target.value==="pr")}><option value="sha">Commit SHA</option><option value="pr">Pull Request</option></select></div>
                    {pull?<div className="form-field"><label htmlFor="impact-pr">{tr("PR 编号")}</label><input required disabled={busy} name="number" id="impact-pr" type="number" min={1}/></div>:["base","head"].map(name=><div key={name} className="form-field">
                        <label htmlFor={"impact-"+name}>{tr(name==="base"?"起始提交":"候选提交")}</label>
                        <input id={"impact-"+name} name={name} required pattern="[A-Fa-f0-9]{40}" disabled={busy} placeholder={tr("完整的 40 位 SHA")}/>
                    </div>)}
                    <button className="button button-primary" disabled={busy}>{tr(busy?"正在分析变更…":"分析变更")}</button>
                </div>
                <p className="form-hint">{tr("按需求中登记的路径匹配。提交号由执行人提供，请核对实际部署版本。分析不会执行测试。")}</p>
            </form>
            {error && <ErrorState message={error}/>}
            {report && <div aria-live="polite">
                <p><code>{report.repository} · {report.base.slice(0,10)} → {report.head.slice(0,10)}</code></p>
                <a className="button button-secondary" download="testos-impact.json" href={"data:application/json;charset=utf-8,"+encodeURIComponent(JSON.stringify(report,null,2))}>{tr("下载变更报告")}</a><p><Verdict value={report.gate}/> · {tr("{0} 个变更文件 · {1} 个验收点 · {2} 条未映射路径",[report.files.length,report.rules.length,report.unmapped.length])}</p>
                <details open={report.unmapped.length > 0}>
                    <summary>{tr("文件变更与覆盖范围")}</summary>
                    {report.files.map(f=><div key={f.path}><code>{f.status} {f.previous && f.previous+" → "}{f.path}</code>{hasRole(session?.roles??[],["owner","admin","operator"]) && <IndependentReview path={f.path} comparison={{repository:report.repository,base:report.base,head:report.head}}/>}</div>)}
                    {report.unmapped.length > 0 && <p className="notice">{tr("未映射，需人工复核")} · {report.unmapped.join(" · ")}</p>}
                </details>
                {report.rules.map(r=><section className="regression-release" key={r.id}>
                    <h3><Verdict value={r.status}/> {r.title} · {r.id}</h3>
                    <p>{r.criterion}</p>
                    <p className="form-hint">{tr("来源：")}{r.source} · {r.source_version} · {r.owner}</p>
                    <p><code>{r.files.join(" · ")}</code></p>
                    {r.tests.map(t=><div key={t.case+":"+t.regression_id} style={{display:"flex",alignItems:"center",gap:12,flexWrap:"wrap",marginBottom:8}}>
                        <Verdict value={t.status}/><span>{t.case} {t.title}</span>
                        {t.run_id && <Link href={"/workspace?run="+encodeURIComponent(t.run_id)}>{tr("查看运行")}</Link>}
                        {t.regression_id && <button className="button button-secondary" onClick={()=>select(t.regression_id!,report.head)}>
                            {tr("选择此回归")}<ArrowRight size={14}/></button>}
                        {t.deployment && <span>{tr("部署证明")} · {tr(deploymentLabels[t.deployment]??t.deployment)}</span>}
                        {t.warnings?.length ? <code>{t.warnings.join(" · ")}</code> : null}
                    </div>)}
                </section>)}
                <p className="form-hint">{tr("结论仅适用于已关联的检查。修改需求或完成运行后请重新分析。")}</p>
            </div>}
        </div>
    </section>;
}
