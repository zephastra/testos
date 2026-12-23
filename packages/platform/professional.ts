import type { Proof, Step } from "./workflow";

export const profiles = {
  steady: "恒定负载",
  step: "阶梯负载",
  stress: "渐增压力",
  spike: "突发负载",
  soak: "稳定性观测",
} as const;
export type Profile = keyof typeof profiles;
export type LocalResult = {
  id: string;
  plan: string;
  gate: "PASS" | "BLOCK" | "INCONCLUSIVE";
  release: "UNDECIDED";
  lifecycle?: {operation:"create"|"update"|"delete";business:string}[];
  record_review?: {after:Record<"page"|"api"|"database",string>}[];
  discrepancies?: string[];
  decisions?: number;
  stops?: string[];
  steps?: { ui: string; api: string; load: string };
  recovery?: string;
  consistency?: string[];
  data_changed?: boolean | null;
  gaps?: number;
  validity?: string;
  performance?: string;
  response?: string;
  requests?: number;
  p95_ms?: number;
  segments?: LocalResult[];
  between_windows_seconds?: (number | null)[];
  measured_seconds?: number;
  requested?: number;
  parts?: string[];
};
export type Pin = {kind:"verification"|"load"|"series"|"form"|"browser";id:string;sha:string};
export type Probe = {digest:string;version:string;review?:string;scope?:string;proof?:Proof};
type Page = {root:string;origin:string;page:string;assets:string[]};
type Draft = {inventory:{tests:number;rules:number};gaps:string[];api?:{steps:{path:string;fields:Record<string,string>}[]}};
type Discovery = {
  ui:Record<string,unknown>;
  discovery:{actions:number;gaps:number;suggested_assets:string[];dynamic_candidates:Record<string,unknown>[]};
};
export type FormMove = {operation:"create"|"update"|"delete";slot:number;value?:number};
export type FormGeneration = {
  generate:FormMove["operation"];records:number;updates:number;
  expected?:string;page_rows?:string;api_rows?:string;rule_revision?:number;
};
export type FormGenerated =
  | {status:"NEEDS_REVIEW";execution:"NOT_RUN";actions:FormMove[]}
  | {status:"DRAFT";execution:"NOT_RUN";workflow:string;rule_sha:string};
type FormField = {kind:"select"|"number";low:number|null;high:number|null;step:number;options:number[];samples:number[]};
export type FormProfile = {
  profile:string;source:string;role:string;metric:"rows"|"total";
  operations:FormMove["operation"][];bounds:{create:FormField;update?:FormField};
};
export type FormAdvice = {
  status: "PREVIEW"|"DRAFT"|"CLARIFY"|"INVALID"; category?:string; digest?:string; model?:string; destination?:string;
  proposal?:{actions?:FormMove[];initial:number|null; edited:number|null; expectation:"sum"|"count"|"unknown";question:string};
};
export type TextSurvey = {ref:string;time:string};
export type TextAction = {operation:"create"|"update";values:Record<string,string>};
export type TextProposal = {execution:"NOT_RUN"} & (
  | {status:"PREVIEW";model:string;destination:string;approve:string;send:Record<string,unknown>}
  | {status:"DRAFT";workflow:string;draft:{actions:TextAction[]};limit:number}
  | {status:"STOPPED";category:string}
);
export type LocalTools = {
  textSources?:(root:string)=>Promise<{items:TextSurvey[];invalid:number}>;
  textPropose?:(root:string,source:string,goal:string,approved?:string)=>Promise<TextProposal>;
  sources?:(root:string)=>Promise<{profiles:FormProfile[];stale:number}>;
  generate?:(root:string,profile:string,params:FormGeneration)=>Promise<FormGenerated>;
  compile?:(root:string,profile:string,moves:FormMove[])=>Promise<{workflow:string}>;
  suggest?:(form:{requirement:string;minimum:number;maximum:number;controls:string[]},approved?:string)=>Promise<FormAdvice>;
  scan:(p:Page)=>Promise<Draft>;
  preview:(p:Page)=>Promise<{digest:string;version:string}>;
  discover:(p:Page,approved:string)=>Promise<Discovery>;
  open:(root:string, ref:string)=>Promise<{plan:Record<string,unknown>;fixture:string}>;
  save:(root:string,text:string,fixture:string)=>Promise<Pick<Step,"url"|"ref">>;
  result:(root:string,pin:Pin)=>Promise<LocalResult & {mcp:boolean}>;
};
export function needsProbe(n:Step) {
  return !!n.quick || n.kind==="verification";
}
