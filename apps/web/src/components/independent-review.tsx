"use client";
import { useState } from "react";
import { Sparkles } from "lucide-react";
import { useAuth } from "@/components/providers";
import { request } from "@/lib/api";
import { translate as tr, useLocale } from "@/lib/i18n";
import type { CriterionRef } from "@/lib/types";

export type Draft = {title:string;steps:string[];preconditions:string;expected_result:string;basis:string};
type Review = {
    digest:string; model:string; endpoint?:string; preview?:unknown; lines?:Record<string,number[]>;
    result?:{risks?:{category:string;hypothesis:string;verify:string}[];cases?:Draft[];gaps:string[]}
};
type Props = { criterion:CriterionRef; useDraft:(draft:Draft)=>void } |
    {comparison:{base:string;head:string;repository:string};path:string};

export function IndependentReview(props:Props) {
    const {session}=useAuth();
    const {locale}=useLocale();
    const [review,setReview]=useState<Review|null>(null);
    const [error,setError]=useState("");
    const [busy,setBusy]=useState(false);
    const draft="criterion" in props;
    async function load(digest?:string) {
        setBusy(true); setError("");
        try {
            const input=draft?{criterion:props.criterion}:{comparison:props.comparison,path:props.path};
            const response=await request<Review>(draft?"/requirements/acceptance-drafts":"/change-impact/risk",
                session?.access_token,{method:"POST",body:JSON.stringify({...input,language:locale==="en-US"?"en":"zh",approved_digest:digest})});
            setReview(response);
        } catch(e) {setError(String(e)); setReview(null);}
        finally {setBusy(false);}
    }
    return <div style={{marginBlock:8,overflowWrap:"anywhere"}}>
        {!review && <button type="button" className="button button-secondary" disabled={busy} onClick={()=>void load()}>
            <Sparkles size={15}/>{tr(draft?"预览独立验收输入":"预览风险分析输入")}
        </button>}
        {busy && <span role="status"> {tr("处理中…")}</span>}
        {error && <p role="alert">{error}</p>}
        {review && <section className="regression-release">
            <strong>{review.model} · {review.endpoint ?? tr("AI 建议，待人工复核")}</strong>
            {review.lines && <p>{tr("差异行号（每类最多显示 12 行）")} · {Object.entries(review.lines).map(([k,v])=>k+" "+v.join(", ")).join(" / ")}</p>}
            {!review.result ? <>
                <p>{tr(draft?"仅发送以下验收点，请确认不含敏感信息。":"仅发送以下类别。源码、路径和行号保留在 TestOS。")}</p>
                <pre style={{whiteSpace:"pre-wrap"}}>{JSON.stringify(review.preview,null,2)}</pre>
                <button type="button" className="button button-primary" disabled={busy} onClick={()=>void load(review.digest)}>{tr("确认发送并调用一次模型")}</button>
            </> : <>
                {review.result.risks?.map((v,i)=><div key={i}><h4>{v.category}</h4><p>{v.hypothesis}</p><p>{tr("建议验证")} · {v.verify}</p></div>)}
                {review.result.cases?.map((v,i)=><article key={i}>
                    <h4>{v.title}</h4><blockquote>{v.basis}</blockquote><p>{v.preconditions}</p>
                    <ol>{v.steps.map((s,j)=><li key={j}>{s}</li>)}</ol>
                    <p>{tr("预期结果")} · {v.expected_result}</p>
                    {draft && <button type="button" className="button button-secondary" onClick={()=>props.useDraft(v)}>{tr("带入用例编辑器")}</button>}
                </article>)}
                {review.result.gaps.map((gap,i)=><p key={i}>{tr("待澄清")} · {gap}</p>)}
                <a className="button button-secondary" download="testos-review.json" href={"data:application/json;charset=utf-8,"+encodeURIComponent(JSON.stringify({...review,...props},null,2))}>{tr("下载建议")}</a>
            </>}
            <button type="button" className="button button-secondary" disabled={busy} onClick={()=>setReview(null)}>{tr("关闭")}</button>
        </section>}
    </div>;
}
