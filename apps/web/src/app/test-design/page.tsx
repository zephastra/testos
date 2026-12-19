"use client";
import { askConfirm } from "@testos/ui/decision";
import {LinkRecord,useProjects} from "@testos/features/project-space";
import { Assets } from "@testos/features/catalog";
import { translate as tr, useLocale } from "@/lib/i18n";
import { IndependentReview, type Draft } from "@/components/independent-review";
import Link from "next/link";
import { useState } from "react";
import { hasRole, useAuth } from "@/components/providers";
import { Badge, ErrorState, Modal } from "@/components/ui";
import { request } from "@/lib/api";
import { useData } from "@/lib/use-data";
import type {
  CaseCheck,
  CaseData,
  DatasetData,
  RequirementCoverage,
  RequirementData,
  TestAsset,
} from "@/lib/types";
type Tab = "requirements" | "test-cases" | "datasets";
type Asset = TestAsset<RequirementData | CaseData | DatasetData>;
const titles = {
  get requirements() {
    return tr("需求");
  },
  get "test-cases"() {
    return tr("用例");
  },
  get datasets() {
    return tr("测试数据");
  },
};
const labels: Record<string, string> = {
  get PASS() {
    return tr("关联检查通过");
  },
  get FAIL() {
    return tr("检查失败");
  },
  get NEEDS_REVIEW() {
    return tr("待复核");
  },
  get NOT_ASSESSED() {
    return tr("无法判定");
  },
  get NOT_DESIGNED() {
    return tr("未设计");
  },
  get NOT_RUN() {
    return tr("未执行");
  },
};
function State({ value }: { value: string }) {
  useLocale();
  return (
    <Badge
      tone={
        value === "PASS" ? "success" : value === "FAIL" ? "danger" : "neutral"
      }
    >
      {labels[value] ?? value}
    </Badge>
  );
}
const refValue = (ref: { id: string; version: number }) =>
  `${ref.id}@${ref.version}`;
function parseRef(value: string) {
  const [id, version] = value.split("@");
  return { id, version: Number(version) };
}
export default function TestDesignPage() {
  useLocale();
  const { session } = useAuth();
  const canEdit = hasRole(session?.roles ?? [], ["owner", "admin", "operator"]);
  const requirements = useData<TestAsset<RequirementData>[]>(
    "/requirements",
    [],
  );
  const cases = useData<TestAsset<CaseData>[]>("/test-cases", []);
  const datasets = useData<TestAsset<DatasetData>[]>("/datasets", []);
  const coverage = useData<RequirementCoverage[]>(
    "/requirements/coverage",
    [],
    5000,
  );
  const project=useProjects();
  const [tab, setTab] = useState<Tab>((project.category||"requirements") as Tab);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Asset | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [checks, setChecks] = useState<CaseCheck[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<Asset[] | null>(null);
  const source =
    tab === "requirements"
      ? requirements
      : tab === "test-cases"
        ? cases
        : datasets;

  const visible=(kind:string,id:string)=>!project.category&&!project.id||project.ownerOf(kind,id)===project.id;
  const legacy=project.id && !project.current?.archived
    ? (source.data as Asset[]).filter(r=>!project.ownerOf(tab,r.id)) : [];
  const all = (source.data as Asset[]).filter(r=>visible(tab,r.id)&&(!project.query||r.content.title.toLowerCase().includes(project.query.toLowerCase())));
  function newCheck(): CaseCheck {
    const req = requirements.data.find(r=>visible("requirements",r.id));
    return {
      metric: "http_req_duration",
      expression: "p(95)<500",
      requirement: {
        id: req?.id ?? "",
        version: req?.version ?? 1,
        criterion_id: req?.content.criteria[0]?.id ?? "",
      },
    };
  }
  function showEditor(record: Asset | null) {
    if (
      record?.kind === "test_case" &&
      (record.content as CaseData).checks.some((c) => c.kind === "browser")
    ) {
      setHistory([record]);
      return;
    }
    setDraft(null);
    setEditing(record);
    setError(null);
    setOpen(true);
    setChecks(
      tab === "test-cases" && record
        ? (record.content as CaseData).checks
        : [newCheck()],
    );
  }
  function updateCheck(index: number, patch: Partial<CaseCheck>) {
    setChecks((current) =>
      current.map((c, i) => (i === index ? { ...c, ...patch } : c)),
    );
  }
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const f = new FormData(event.currentTarget);
    const common = { id: String(f.get("id")), title: String(f.get("title")) };
    try {
      let payload: unknown;
      if (tab === "requirements") {
        const criteria = String(f.get("criteria"))
          .split("\n")
          .filter((line) => line.trim())
          .map((line, index) => {
            const separator = line.indexOf("|");
            return separator < 0
              ? { id: `ac-${index + 1}`, description: line.trim() }
              : {
                  id: line.slice(0, separator).trim(),
                  description: line.slice(separator + 1).trim(),
                };
          });
        const repository = String(f.get("repository")).trim().toLowerCase();
        const paths = String(f.get("paths"))
          .split("\n")
          .map((p) => p.trim())
          .filter(Boolean);
        if (!!repository !== !!paths.length)
          throw new Error(tr("请同时填写仓库和路径"));
        payload = {
          ...common,
          code_scope: repository ? { repository, paths } : null,
          description: String(f.get("description")),
          source_kind: String(f.get("source_kind")),
          source_ref: String(f.get("source_ref")),
          source_version: String(f.get("source_version")),
          confirmed: f.get("confirmed") === "on",
          criteria,
        };
      } else if (tab === "datasets") {
        const parameters = JSON.parse(String(f.get("parameters") || "{}"));
        if (
          !parameters ||
          Array.isArray(parameters) ||
          typeof parameters !== "object" ||
          Object.values(parameters).some((v) => typeof v !== "string")
        )
          throw new Error(tr("参数必须是 JSON 对象，且每个值都是字符串。"));
        payload = {
          ...common,
          description: String(f.get("description")),
          parameters,
          preparation: String(f.get("preparation")),
          cleanup: String(f.get("cleanup")),
        };
      } else {
        payload = {
          ...common,
          preconditions: String(f.get("preconditions")),
          steps: String(f.get("steps"))
            .split("\n")
            .filter((s) => s.trim()),
          expected_result: String(f.get("expected_result")),
          dataset: f.get("dataset") ? parseRef(String(f.get("dataset"))) : null,
          checks,
        };
      }
      await request(`/${tab}`, session?.access_token, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      project.bind(tab,common.id,project.id);
      requirements.reload();
      cases.reload();
      datasets.reload();
      coverage.reload();
      setOpen(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : tr("保存失败"));
    } finally {
      setBusy(false);
    }
  }
  async function showHistory(record: Asset) {
    setError(null);
    try {
      const records = await request<Asset[]>(
        `/${tab}?latest=false`,
        session?.access_token,
      );
      setHistory(records.filter((r) => r.id === record.id));
    } catch (cause) {
      setError(String(cause));
    }
  }
  const reqForm = editing?.content as RequirementData | undefined;
  const dataForm = editing?.content as DatasetData | undefined;
  const caseForm = (editing?.content ?? draft) as CaseData | undefined;
  return (
    <>
      <Assets<Tab>
        totals={{
          requirements:requirements.loading||requirements.error?undefined:requirements.data.filter(r=>visible("requirements",r.id)).length,
          "test-cases":cases.loading||cases.error?undefined:cases.data.filter(r=>visible("test-cases",r.id)).length,
          datasets:datasets.loading||datasets.error?undefined:datasets.data.filter(r=>visible("datasets",r.id)).length
        }}
        title={tr("需求与用例")}
        description={tr(
          "保存测试依据、验收检查和数据版本，追溯到实际执行结果。",
        )}
        actions={
          canEdit ? (
            <button
              className="button button-primary"
              onClick={() => showEditor(null)}
            >
              {tr("新建")}
              {titles[tab]}
            </button>
          ) : undefined
        }
        tabs={titles}
        active={tab}
        onChange={(key) => {
          setTab(key);
          setError(null);
        }}
        tools={
          <Link href="/scenarios" className="button button-secondary">
            {tr("配置场景并执行")}
          </Link>
        }
        notice={
          <>
            {legacy.length>0&&<details className="pc-unowned">
              <summary>{tr("关联历史资产")} · {legacy.length}</summary>
              {legacy.map(r=><div key={r.id} className="px-row">
                <span>{r.content.title} · v{r.version}</span>
                <button className="button button-secondary" onClick={async ()=>{
                  if(await askConfirm(tr("关联项目")+" · "+project.current?.name+" / "+r.content.title+"?", tr("确认关联")))project.bind(tab,r.id,project.id)
                }}>{tr("关联项目")}</button>
              </div>)}
            </details>}
            {[source.error, coverage.error, error]
              .filter(Boolean)
              .map((message, i) => (
                <ErrorState
                  key={i}
                  message={message!}
                  retry={() => {
                    source.reload();
                    coverage.reload();
                  }}
                />
              ))}
            <div className="notice">
              {tr(
                "当前自动执行支持 HTTP 性能验收。用例步骤、前置条件和数据准备/清理说明不会被当成已自动执行；只有绑定的指标检查会回填结果。关联检查通过不代表需求已被充分验证。",
              )}
            </div>
          </>
        }
        loading={source.loading}
        empty={tr(
          "先创建需求和验收点，再编写关联用例；需要固定输入时创建测试数据。",
        )}
        columns={[tr("标识 / 版本"), tr("名称"), tr("关联与状态")]}
        rows={all.map((record) => ({
          id: record.id,
          name: <>{record.content.title} <LinkRecord type={tab} record={record.id}/></>,
          description: "v" + record.version,
          preview: tab==="datasets"?<table className="lib-table">
            <thead><tr><th>{tr("参数")}</th><th>{tr("值")}</th></tr></thead>
            <tbody>{Object.entries((record.content as DatasetData).parameters).map(([name,value])=>
              <tr key={name}><td>{name}</td><td>{value}</td></tr>)}</tbody>
          </table>:null,
          state: (
            <>
              {tab === "requirements" ? (
                <State
                  value={
                    coverage.data.find((c) => c.requirement.id === record.id)
                      ?.status ?? "NOT_DESIGNED"
                  }
                />
              ) : tab === "test-cases" ? (
                <div>
                  {(record.content as CaseData).checks.map((c, i) => (
                    <div key={i}>
                      {refValue(c.requirement)} / {c.requirement.criterion_id}
                    </div>
                  ))}
                  <small>
                    {tr("数据：")}
                    {(record.content as CaseData).dataset
                      ? refValue((record.content as CaseData).dataset!)
                      : tr("无")}
                  </small>
                </div>
              ) : (
                <span>
                  {
                    Object.keys((record.content as DatasetData).parameters)
                      .length
                  }
                  {tr("个非敏感查询参数")}
                </span>
              )}
            </>
          ),
          action: (
            <>
              {canEdit ? (
                <button
                  className="button button-secondary"
                  onClick={() => showEditor(record)}
                >
                  {tr("修订")}
                </button>
              ) : null}{" "}
              <button
                className="button button-secondary"
                onClick={() => void showHistory(record)}
              >
                {tr("历史")}
              </button>
            </>
          ),
        }))}
      />
      {tab === "requirements"
        ? coverage.data.filter(c=>all.some(r=>r.id===c.requirement.id)).map((item) => (
            <section
              className="card"
              style={{ marginTop: 20 }}
              key={refValue(item.requirement)}
            >
              <div className="card-header">
                <h2>
                  {item.requirement.content.title} · v{item.requirement.version}
                </h2>
                <State value={item.status} />
              </div>
              <div className="card-body">
                <p>
                  {tr("来源：")}
                  {item.requirement.content.source_ref} ·{" "}
                  {item.requirement.content.source_version} ·{" "}
                  {item.requirement.content.confirmed
                    ? tr("人工已确认")
                    : tr("尚未确认")}
                </p>
                {item.requirement.content.code_scope && (
                  <p>
                    {item.requirement.content.code_scope.repository} ·{" "}
                    {item.requirement.content.code_scope.paths.join(", ")}
                  </p>
                )}
                {item.criteria.map((c) => (
                  <div key={c.id} style={{ marginTop: 12 }}>
                    <strong>
                      {c.id}：{c.description}
                    </strong>{" "}
                    <State value={c.status} />
                    {canEdit && item.requirement.content.confirmed && (
                      <IndependentReview
                        criterion={{
                          id: item.requirement.id,
                          version: item.requirement.version,
                          criterion_id: c.id,
                        }}
                        useDraft={(v) => {
                          setTab("test-cases");
                          setEditing(null);
                          setError(null);
                          setDraft(v);
                          setChecks([
                            {
                              metric: "http_req_duration",
                              expression: "",
                              requirement: {
                                id: item.requirement.id,
                                version: item.requirement.version,
                                criterion_id: c.id,
                              },
                            },
                          ]);
                          setOpen(true);
                        }}
                      />
                    )}
                    {c.checks.map((check, i) => (
                      <p className="cell-muted" key={i}>
                        {check.case_id}@{check.case_version} ·{" "}
                        {check.run_id ? (
                          <Link href={`/runs/${check.run_id}`}>
                            {tr("查看运行")}
                          </Link>
                        ) : (
                          tr("尚未运行")
                        )}
                      </p>
                    ))}
                  </div>
                ))}
              </div>
            </section>
          ))
        : null}
      <Modal
        open={open}
        title={`${editing ? tr("修订") : tr("新建")}${titles[tab]}${editing ? tr(" · 将创建 v{0}", [editing.version + 1]) : ""}`}
        onClose={() => setOpen(false)}
      >
        <form onSubmit={save} key={`${tab}-${editing?.id}-${editing?.version}`}>
          <div className="modal-body">
            <div className="form-field">
              <label>{tr("标识 ID")}</label>
              <input
                name="id"
                defaultValue={editing?.id}
                readOnly={Boolean(editing)}
                required
                pattern="[a-zA-Z0-9_-]+"
                placeholder={tr("例如 REQ-001")}
              />
            </div>
            <div className="form-field">
              <label>{tr("名称")}</label>
              <input
                name="title"
                defaultValue={editing?.content.title ?? draft?.title}
                required
              />
            </div>
            {tab === "requirements" ? (
              <>
                <div className="form-field">
                  <label>{tr("需求描述")}</label>
                  <textarea
                    name="description"
                    defaultValue={reqForm?.description}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>{tr("来源类型")}</label>
                  <select
                    name="source_kind"
                    defaultValue={reqForm?.source_kind ?? "human_spec"}
                  >
                    <option value="human_spec">{tr("人工定义")}</option>
                    <option value="document">{tr("文档或契约")}</option>
                    <option value="ai_inferred">
                      {tr("AI 推测（需要复核）")}
                    </option>
                  </select>
                </div>
                <div className="form-field">
                  <label>{tr("来源位置")}</label>
                  <input
                    name="source_ref"
                    defaultValue={reqForm?.source_ref}
                    required
                    placeholder={tr("需求文档地址、章节或说明")}
                  />
                </div>
                <div className="form-field">
                  <label>{tr("来源版本")}</label>
                  <input
                    name="source_version"
                    defaultValue={reqForm?.source_version}
                    required
                    placeholder={tr("文档版本号或内容哈希")}
                  />
                </div>
                <div className="form-field">
                  <label>{tr("验收点（每行：固定 ID | 描述）")}</label>
                  <textarea
                    name="criteria"
                    rows={5}
                    defaultValue={reqForm?.criteria
                      .map((c) => `${c.id} | ${c.description}`)
                      .join("\n")}
                    placeholder={tr("latency | 稳态 p95 延迟小于 500ms")}
                    required
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="repo">{tr("GitHub 仓库（可选）")}</label>
                  <input
                    id="repo"
                    name="repository"
                    defaultValue={reqForm?.code_scope?.repository}
                    placeholder="owner/repo"
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="paths">
                    {tr("关联文件或目录，每行一个，目录以 / 结尾")}
                  </label>
                  <textarea
                    id="paths"
                    name="paths"
                    rows={3}
                    defaultValue={reqForm?.code_scope?.paths.join("\n")}
                    placeholder="src/orders/"
                  />
                </div>
                <label>
                  <input name="confirmed" type="checkbox" />
                  {tr("我已确认本版本的需求和验收依据")}
                </label>
                <p className="form-hint">
                  {tr(
                    "修订会保留旧版。新增版本后，旧用例与旧运行不会自动证明新版需求通过。",
                  )}
                </p>
              </>
            ) : tab === "datasets" ? (
              <>
                <div className="form-field">
                  <label>{tr("数据说明")}</label>
                  <textarea
                    name="description"
                    defaultValue={dataForm?.description}
                  />
                </div>
                <div className="form-field">
                  <label>{tr("固定查询参数（JSON，值必须为字符串）")}</label>
                  <textarea
                    name="parameters"
                    rows={5}
                    defaultValue={JSON.stringify(
                      dataForm?.parameters ?? {},
                      null,
                      2,
                    )}
                  />
                </div>
                <p className="form-hint">
                  {tr(
                    "仅保存非敏感输入。参数将实际加入目标 URL；不要填写密码、令牌或 Cookie。",
                  )}
                </p>
                <div className="form-field">
                  <label>{tr("运行前准备说明")}</label>
                  <textarea
                    name="preparation"
                    defaultValue={dataForm?.preparation}
                  />
                </div>
                <div className="form-field">
                  <label>{tr("运行后清理说明")}</label>
                  <textarea name="cleanup" defaultValue={dataForm?.cleanup} />
                </div>
                <p className="form-hint">
                  {tr(
                    "准备和清理为人工说明，不会执行脚本。已有用例继续引用原数据版本。",
                  )}
                </p>
              </>
            ) : (
              <>
                <div className="form-field">
                  <label>{tr("前置条件")}</label>
                  <textarea
                    name="preconditions"
                    defaultValue={caseForm?.preconditions}
                  />
                </div>
                <div className="form-field">
                  <label>{tr("测试步骤（每行一步，作为执行说明）")}</label>
                  <textarea
                    name="steps"
                    rows={4}
                    defaultValue={caseForm?.steps.join("\n")}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>{tr("预期结果")}</label>
                  <textarea
                    name="expected_result"
                    defaultValue={caseForm?.expected_result}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>{tr("数据版本")}</label>
                  <select
                    name="dataset"
                    defaultValue={
                      caseForm?.dataset ? refValue(caseForm.dataset) : ""
                    }
                  >
                    <option value="">{tr("不使用固定数据")}</option>
                    {datasets.data.filter(r=>visible("datasets",r.id)).map((d) => (
                      <option value={refValue(d)} key={refValue(d)}>
                        {d.content.title} · {refValue(d)}
                      </option>
                    ))}
                    {caseForm?.dataset &&
                    !datasets.data.some(
                      (d) => refValue(d) === refValue(caseForm.dataset!),
                    ) ? (
                      <option value={refValue(caseForm.dataset)}>
                        {tr("历史版本")}
                        {refValue(caseForm.dataset)}
                      </option>
                    ) : null}
                  </select>
                </div>
                {draft && (
                  <p className="notice">
                    {tr(
                      "请核对原文并手动设置适用的指标，无法量化的用例请保留为草稿。",
                    )}{" "}
                    · {draft.basis}
                  </p>
                )}
                <h3>{tr("自动验收检查")}</h3>
                {checks.map((check, index) => {
                  const req = requirements.data.find(
                    (r) => refValue(r) === refValue(check.requirement),
                  );
                  return (
                    <fieldset
                      key={index}
                      style={{
                        marginBottom: 16,
                        padding: 12,
                        border: "1px solid var(--border)",
                      }}
                    >
                      <div className="form-field">
                        <label>{tr("关联需求版本")}</label>
                        <select
                          required
                          value={refValue(check.requirement)}
                          onChange={(e) => {
                            const ref = parseRef(e.target.value);
                            const record = requirements.data.find(
                              (r) => r.id === ref.id,
                            );
                            updateCheck(index, {
                              requirement: {
                                ...ref,
                                criterion_id:
                                  record?.content.criteria[0]?.id ?? "",
                              },
                            });
                          }}
                        >
                          <option value="">{tr("请选择")}</option>
                          {requirements.data.filter(r=>visible("requirements",r.id)).map((r) => (
                            <option key={refValue(r)} value={refValue(r)}>
                              {r.content.title} · {refValue(r)}
                            </option>
                          ))}
                          {!req && check.requirement.id ? (
                            <option value={refValue(check.requirement)}>
                              {tr("历史版本")}
                              {refValue(check.requirement)}
                              {tr("（建议更新）")}
                            </option>
                          ) : null}
                        </select>
                      </div>
                      <div className="form-field">
                        <label>{tr("关联验收点")}</label>
                        <select
                          required
                          value={check.requirement.criterion_id}
                          onChange={(e) =>
                            updateCheck(index, {
                              requirement: {
                                ...check.requirement,
                                criterion_id: e.target.value,
                              },
                            })
                          }
                        >
                          {req?.content.criteria.map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.id} · {c.description}
                            </option>
                          ))}
                          {!req ? (
                            <option value={check.requirement.criterion_id}>
                              {check.requirement.criterion_id ||
                                tr("请先创建需求")}
                            </option>
                          ) : null}
                        </select>
                      </div>
                      <div className="form-field">
                        <label>{tr("指标")}</label>
                        <select
                          value={check.metric}
                          onChange={(e) =>
                            updateCheck(index, {
                              metric: e.target.value,
                              expression: draft
                                ? ""
                                : e.target.value === "http_req_failed"
                                  ? "rate<0.01"
                                  : "p(95)<500",
                            })
                          }
                        >
                          <option value="http_req_duration">
                            {tr("请求延迟")}
                          </option>
                          <option value="http_req_failed">
                            {tr("HTTP 错误率")}
                          </option>
                        </select>
                      </div>
                      <div className="form-field">
                        <label>{tr("判定表达式")}</label>
                        <input
                          value={check.expression}
                          onChange={(e) =>
                            updateCheck(index, { expression: e.target.value })
                          }
                          required
                        />
                      </div>
                      {checks.length > 1 ? (
                        <button
                          type="button"
                          className="button button-secondary"
                          onClick={() =>
                            setChecks((items) =>
                              items.filter((_, i) => i !== index),
                            )
                          }
                        >
                          {tr("移除此检查")}
                        </button>
                      ) : null}
                    </fieldset>
                  );
                })}
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => setChecks((items) => [...items, newCheck()])}
                  disabled={!requirements.data.length}
                >
                  {tr("添加验收检查")}
                </button>
              </>
            )}
            {error ? (
              <p className="error-state" role="alert">
                {error}
              </p>
            ) : null}
          </div>
          <div className="modal-footer">
            <button
              type="button"
              className="button button-secondary"
              onClick={() => setOpen(false)}
            >
              {tr("取消")}
            </button>
            <button
              className="button button-primary"
              disabled={
                busy || (tab === "test-cases" && !requirements.data.length)
              }
            >
              {tr("保存")}
              {editing ? tr("新版本") : ""}
            </button>
          </div>
        </form>
      </Modal>
      <Modal
        open={history !== null}
        title={tr("版本历史")}
        onClose={() => setHistory(null)}
      >
        <div className="modal-body">
          {history?.map((record) => (
            <details key={refValue(record)} style={{ marginBottom: 12 }}>
              <summary>
                {refValue(record)} · {record.created_at}
              </summary>
              <pre style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>
                {JSON.stringify(record.content, null, 2)}
              </pre>
            </details>
          ))}
        </div>
      </Modal>
    </>
  );
}
