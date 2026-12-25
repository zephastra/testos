"use client";

import { useEffect, useRef, useState } from "react";
import { translate as tr } from "@testos/i18n";
import type { TourRow } from "@testos/platform/ui-tour";
import { askConfirm } from "@testos/ui/decision";

const categories: Record<string,string> = {
  overlap:"元素遮挡", clipping:"文字截断", alignment:"布局错位", contrast:"对比度", other:"其他",
};
const cells: Record<string,string> = {
  NW:"左上", N:"上方", NE:"右上", W:"左侧", C:"中央", E:"右侧", SW:"左下", S:"下方", SE:"右下",
};
const known = (k:string,r:string)=>Object.hasOwn(categories,k)&&Object.hasOwn(cells,r);
const describe = (k:string,r:string)=>tr(cells[r])+" · "+tr(categories[k]);

export function VisualReview({image,send,disabled}:{
  image:TourRow;
  send:(request:TourRow)=>Promise<TourRow>;
  disabled?:boolean;
}){
  const [reply,setReply]=useState<TourRow>();
  const [error,fail]=useState("");
  const [pending,setPending]=useState(false);
  const active=useRef(true);
  useEffect(()=>{active.current=true;return ()=>{active.current=false}},[]);
  const hints=Array.isArray(image.hints)?image.hints.filter(
    v=>Array.isArray(v)&&known(v[0],v[1])
  ):[];

  async function analyze(){
    const {ticket,key,sha}=image;
    const ref={ticket,key,sha,format:"visual.v1"};
    setPending(true);fail("");
    try{
      const info=await send({...ref,action:"provider"});
      if(!active.current)return;
      if(info.format!==ref.format||!info.digest||!info.name)throw Error();
      const ok=await askConfirm([tr("仅发送当前预览截图，可能含有业务信息。确认调用一次模型？"),
        info.name,key+" · "+sha.slice(0,12)].join("\n"),tr("确认发送"));
      if(!ok||!active.current)return;
      const result=await send({...ref,action:"vision",approved:info.digest});
      if(!active.current)return;
      const v=result.review;
      if(result.reference!==sha||result.format!==ref.format||result.digest!==info.digest||
          typeof result.model!=="string"||!["none","uncertain","findings"].includes(v?.status)||
          !Array.isArray(v.findings)||v.findings.length>5||
          (v.status==="findings")!==Boolean(v.findings.length)||
          v.findings.some((f:TourRow)=>!known(f.kind,f.region)||
            [f.observation,f.check].some(s=>typeof s!=="string"||!s.trim()||s.length>220)))throw Error();
      setReply(result);
    }catch{
      fail(tr("本次未获得有效诊断。请检查图片模型配置、配对与截图，或手动复核。"));
    }finally{setPending(false)}
  }
  return <section className="visual-review">
    {!!hints.length&&<div className="visual-hints">
      <strong>{tr("浏览器测量线索")}</strong>
      {hints.map(([kind,region],i)=><p key={i}>{describe(kind,region)} · {tr(kind==="clipping"?
        "文字超出裁剪区域":"控件中心被其他元素命中")}</p>)}
    </div>}
    <small>{tr("视觉建议仅供人工复核，不改变原始结果。")}</small>
    <button disabled={disabled||pending} className="button button-secondary" onClick={analyze}>
      {tr(pending?"正在复核截图":"AI 视觉复核")}
    </button>
    {error&&<p role="alert">{error}</p>}
    {reply&&<div role="status" className="visual-response">
      <small>{reply.model} · {image.sha.slice(0,12)}</small>
      {reply.review.status==="none"&&<p>{tr("模型未发现明显缺陷，仍需人工核对。")}</p>}
      {reply.review.status==="uncertain"&&<p>{tr("模型无法判断，请查看原图。")}</p>}
      {reply.review.findings.map((f:TourRow,i:number)=><article key={i}>
        <strong>{describe(f.kind,f.region)}</strong>
        <p>{f.observation}</p><p>{tr("人工核对")} · {f.check}</p>
      </article>)}
    </div>}
  </section>
}
