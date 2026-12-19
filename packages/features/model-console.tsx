"use client";
import { translate as tr, useLocale } from "@testos/i18n";
import { Badge } from "@testos/ui";
import { useState } from "react";
import {
  BrainCircuit,
  Plus,
  Trash2,
  PlugZap,
  ShieldCheck,
  Server,
  Layers,
} from "lucide-react";
import type { ModelCatalog, ModelService } from "@testos/platform/models";

export function ModelConsole({
  catalog,
  service,
  loading = false,
}: {
  catalog: ModelCatalog;
  service: ModelService;
  loading?: boolean;
}) {
  const { locale } = useLocale();
  const device = service.scope === "device";
  const [working, setBusy] = useState(false);
  const busy = working || loading;
  const [dirty, mark] = useState(false);
  const lang = (zh: string, en: string) => (locale === "en-US" ? en : zh);
  const [selected, setSelected] = useState<string | null>(null);

  const [results, setResults] = useState<
    Record<string, { kind: string; message: string; details?: string }>
  >({});
  const [confirmRemoval, setConfirmRemoval] = useState(false);
  const [formRevision, setFormRevision] = useState(0);

  const profiles = catalog?.connections ?? [];
  const active = profiles.find((item) => item.is_default);
  const profile =
    selected === "new"
      ? undefined
      : (profiles.find((item) => item.id === selected) ??
        active ??
        profiles[0]);
  const result = results[profile?.id ?? "new"];

  function select(id: string) {
    mark(false);
    setSelected(id);
    setFormRevision((value) => value + 1);
    setConfirmRemoval(false);
  }

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const input = new FormData(form);
    if (busy) return;
    if (
      profile?.has_key &&
      String(input.get("base_url")).trim().replace(/\/+$/, "") !==
        profile.base_url.replace(/\/+$/, "") &&
      !input.get("api_key") &&
      !input.has("clear_key")
    ) {
      setResults((prev) => ({
        ...prev,
        [profile.id]: {
          kind: "error",
          message: lang(
            "地址已更改，请重新输入密钥或明确清除。",
            "Enter a new key or clear the existing key for a different URL.",
          ),
        },
      }));
      return;
    }
    setBusy(true);
    try {
      const id = await service.save(profile?.id, {
        name: String(input.get("name") ?? "").trim() || null,
        model: String(input.get("model") ?? "").trim(),
        base_url: String(input.get("base_url") ?? "").trim(),
        api_key: String(input.get("api_key") ?? "") || null,
        clear_key: input.get("clear_key") === "on",
        ...(!device
          ? {
              max_output_tokens: Number(input.get("max_output_tokens")),
              max_daily_plans: Number(input.get("max_daily_plans")),
            }
          : {}),
      });
      form.reset();
      setConfirmRemoval(false);
      mark(false);
      setSelected(id);
      setFormRevision((value) => value + 1);
      setResults((previous) => ({
        ...previous,
        [id]: { kind: "success", message: tr("已保存，可以测试连接。") },
      }));
    } catch (error) {
      setResults((previous) => ({
        ...previous,
        [profile?.id ?? "new"]: {
          kind: "error",
          message: error instanceof Error ? error.message : String(error),
        },
      }));
    } finally {
      setBusy(false);
    }
  }

  async function manage(action: "test" | "default" | "remove") {
    if (!profile || busy || dirty) return;
    const id = profile.id;
    setBusy(true);
    setResults((previous) => ({
      ...previous,
      [id]: {
        kind: "pending",
        message: tr(action === "test" ? "正在请求模型服务" : "正在更新连接"),
      },
    }));
    try {
      const removing = action === "remove";
      const result = await service.manage(action, id);
      if (removing) {
        select(profiles.find((item) => item.id !== id)?.id ?? "new");
      } else {
        setResults((previous) => ({
          ...previous,
          [id]: {
            kind: "success",
            message:
              action === "test"
                ? tr("真实模型连接成功：{0}", [result.model])
                : tr("已设为默认连接。"),
          },
        }));
      }
    } catch (error) {
      const diagnostics = service.describeError?.(error);
      setResults((previous) => ({
        ...previous,
        [id]: {
          kind: "error",
          message: error instanceof Error ? error.message : String(error),
          details: diagnostics,
        },
      }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="model-console" aria-label={tr("模型连接")}>
      <aside className="model-rail">
        <div className="model-head">
          <h2>{tr("模型连接")}</h2>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => select("new")}
            disabled={busy}
          >
            <Plus size={16} />
            {tr("添加连接")}
          </button>
        </div>
        <div className="model-scope">
          <Layers size={15} />
          {device
            ? lang("本机 · 个人配置", "Device · Personal")
            : lang("工作空间 · 团队配置", "Workspace · Shared")}
          <b>{profiles.length}</b>
        </div>
        <div className="model-items">
          {profiles.map((item) => (
            <button
              type="button"
              key={item.id}
              className="model-item"
              aria-pressed={profile?.id === item.id}
              onClick={() => select(item.id)}
              disabled={busy}
            >
              <BrainCircuit size={19} className="model-icon" />
              <span>
                <strong>{item.name}</strong>
                <small>
                  {item.model}
                  {item.is_default ? " · " + tr("默认") : ""}
                </small>
              </span>
            </button>
          ))}
          {!profiles.length ? (
            <div className="model-empty">
              <BrainCircuit size={28} />
              <strong>{tr("还没有模型连接。")}</strong>
              <small>
                {lang(
                  "选择服务并保存第一个连接。",
                  "Pick a service and save your first connection.",
                )}
              </small>
            </div>
          ) : null}
        </div>
      </aside>
      <section className="model-detail">
        <div className="model-head">
          <div>
            <span className="model-kicker">
              <Server size={13} /> MODEL GATEWAY
            </span>
            <h2>{profile?.name ?? tr("添加模型连接")}</h2>
            <p>{profile?.base_url ?? tr("兼容 OpenAI 的模型服务")}</p>
          </div>
          {profile ? (
            <Badge tone={profile.has_key ? "success" : "neutral"}>
              {tr(profile.has_key ? "密钥已保存" : "无密钥")}
            </Badge>
          ) : null}
        </div>
        <form
          key={[profile?.id, profile?.revision, formRevision].join(":")}
          className="model-panel"
          onSubmit={save}
          onChange={() => {
            mark(true);
            setConfirmRemoval(false);
          }}
        >
          <fieldset disabled={busy} className="model-fields">
            {!profile && (
              <div className="model-presets">
                {Object.entries({
                  OpenAI: "https://api.openai.com/v1",
                  DeepSeek: "https://api.deepseek.com",
                  ...(device ? { Ollama: "http://127.0.0.1:11434/v1" } : {}),
                }).map(([title, url]) => (
                  <button
                    key={title}
                    type="button"
                    onClick={(e) => {
                      const form = e.currentTarget.form!;
                      (
                        form.elements.namedItem("base_url") as HTMLInputElement
                      ).value = url;
                      (
                        form.elements.namedItem("api_key") as HTMLInputElement
                      ).value = "";
                      mark(true);
                      (
                        form.elements.namedItem("model") as HTMLInputElement
                      ).focus();
                    }}
                  >
                    {title}
                  </button>
                ))}
              </div>
            )}
            <div className="form-row">
              <div className="form-field">
                <label htmlFor="connection-name">{tr("连接名称")}</label>
                <input
                  id="connection-name"
                  name="name"
                  maxLength={80}
                  defaultValue={profile?.name}
                  placeholder="DeepSeek Flash"
                />
              </div>
              <div className="form-field">
                <label htmlFor="model-name">{tr("模型名称")}</label>
                <input
                  id="model-name"
                  name="model"
                  maxLength={device ? 160 : 128}
                  defaultValue={profile?.model}
                  placeholder="deepseek-flash"
                  required
                />
              </div>
            </div>
            <div className="form-field">
              <label htmlFor="model-url">{tr("API 基础地址")}</label>
              <input
                id="model-url"
                name="base_url"
                type="url"
                placeholder="https://api.example.com/v1"
                defaultValue={
                  profile?.base_url ??
                  (device ? "https://api.openai.com/v1" : "")
                }
                required
              />
            </div>
            <div className="form-field">
              <label htmlFor="model-key">{tr("API 密钥")}</label>
              <input
                id="model-key"
                name="api_key"
                type="password"
                autoComplete="new-password"
                maxLength={4096}
                placeholder={tr(
                  profile?.has_key
                    ? "已加密保存；留空保留现有密钥"
                    : "填写供应商密钥",
                )}
              />
              {profile?.has_key ? (
                <label className="ai-checkbox">
                  <input type="checkbox" name="clear_key" />
                  {tr("清除已保存的密钥")}
                </label>
              ) : null}
            </div>
            <div className="model-security">
              <ShieldCheck size={16} />
              {device
                ? lang(
                    "密钥由当前 Windows 账户加密。本机 Ollama 可免密钥。",
                    "Windows protects this key. Local Ollama can run without one.",
                  )
                : lang(
                    "密钥在团队服务器加密保存。",
                    "Keys are encrypted on the team server.",
                  )}
            </div>
            {!device && (
              <details>
                <summary>{tr("调用限额")}</summary>
                <div className="form-row">
                  <div className="form-field">
                    <label htmlFor="max-output-tokens">
                      {tr("每次模型调用输出 Token 上限")}
                    </label>
                    <input
                      id="max-output-tokens"
                      name="max_output_tokens"
                      type="number"
                      min={500}
                      max={8000}
                      defaultValue={profile?.max_output_tokens ?? 4000}
                      required
                    />
                  </div>
                  <div className="form-field">
                    <label htmlFor="max-daily-plans">
                      {tr("滚动 24 小时规划和诊断上限")}
                    </label>
                    <input
                      id="max-daily-plans"
                      name="max_daily_plans"
                      type="number"
                      min={1}
                      max={1000}
                      defaultValue={catalog?.max_daily_plans ?? 20}
                      required
                    />
                  </div>
                </div>
                <p className="form-hint">
                  {tr("整个空间共享。已发起的规划和诊断均计入限额。")}
                </p>
              </details>
            )}
            {!catalog?.encryption_ready ? (
              <p role="alert">
                {tr(
                  "服务器尚未设置加密密钥 TESTOS_SECRET_KEY，无法保存模型配置。",
                )}
              </p>
            ) : null}
            {result && (!dirty || result.kind === "error") ? (
              <div
                className="model-result"
                data-kind={result.kind}
                role={result.kind === "error" ? "alert" : "status"}
              >
                <p>{result.message}</p>
                {result.details ? <code>{result.details}</code> : null}
              </div>
            ) : null}
            <div className="model-actions">
              <button
                className="button button-primary"
                disabled={busy || !catalog?.encryption_ready}
              >
                {tr("保存配置")}
              </button>
              {profile ? (
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={busy || dirty}
                  onClick={() => void manage("test")}
                >
                  <PlugZap size={16} />
                  {tr("测试真实连接")}
                </button>
              ) : null}
              {profile && !profile.is_default ? (
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={busy || dirty}
                  onClick={() => void manage("default")}
                >
                  {tr("设为默认")}
                </button>
              ) : null}
              {profile ? (
                <button
                  type="button"
                  className="button button-ghost"
                  disabled={busy || dirty}
                  onClick={() => setConfirmRemoval(true)}
                >
                  <Trash2 size={16} />
                  {tr("删除连接")}
                </button>
              ) : null}
            </div>
            {dirty && (
              <div className="model-actions">
                <span>{lang("有未保存的更改", "Unsaved changes")}</span>
                <button
                  type="button"
                  className="button button-ghost"
                  onClick={() => select(profile?.id ?? "new")}
                >
                  {lang("撤销修改", "Discard changes")}
                </button>
              </div>
            )}
            {confirmRemoval && profile ? (
              <div className="model-result" data-kind="error">
                <p>{tr("删除「{0}」及其保存的密钥？", [profile.name])}</p>
                <div className="model-actions">
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => setConfirmRemoval(false)}
                  >
                    {tr("取消")}
                  </button>
                  <button
                    type="button"
                    className="button button-primary"
                    disabled={busy || dirty}
                    onClick={() => void manage("remove")}
                  >
                    {tr("确认删除")}
                  </button>
                </div>
              </div>
            ) : null}
          </fieldset>
          {profile && (
            <small className="model-muted">
              {lang(
                "测试连接会向服务发送一次简短请求，可能计费。",
                "Connection tests send one short request and may incur charges.",
              )}
            </small>
          )}
        </form>
      </section>
    </section>
  );
}
