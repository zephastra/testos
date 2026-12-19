"use client";

import {SectionHeader} from "@testos/features/panels";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { ModelConsole } from "@testos/features/model-console";
import type { ModelService } from "@testos/platform/models";
import { Globe } from "lucide-react";
import { hasRole, useAuth } from "@/components/providers";
import { PageHeader, ErrorState, Loading, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import { ApiError, request } from "@/lib/api";
import type { AIConnections, AITarget } from "@/lib/types";

export default function AISettings() {
  useLocale();
  const { session } = useAuth();
  const allowed = hasRole(session?.roles ?? [], ["owner", "admin"]);
  const providers = useData<AIConnections | null>(
    allowed ? "/ai/providers" : null,
    null,
    0,
    true,
  );
  const targets = useData<AITarget[]>(allowed ? "/ai/targets" : null, []);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const service: ModelService = {
    scope: "workspace",
    async save(current, input) {
      const id = current ?? crypto.randomUUID().replaceAll("-", "");
      await request("/ai/providers/" + id, session?.access_token, {
        method: "PUT",
        body: JSON.stringify(input),
      });
      providers.reload();
      return id;
    },
    async manage(action, id) {
      const remove = action === "remove";
      const result = await request<{ model?: string }>(
        "/ai/providers/" + id + (remove ? "" : "/" + action),
        session?.access_token,
        { method: remove ? "DELETE" : "POST" },
      );
      if (action !== "test") providers.reload();
      return result ?? {};
    },
    describeError(error) {
      const detail = error instanceof ApiError ? error.detail : null;
      return detail && typeof detail === "object" && "code" in detail
        ? [
            "upstream_status" in detail && detail.upstream_status
              ? "HTTP " + detail.upstream_status
              : null,
            detail.code,
          ]
            .filter(Boolean)
            .join(" · ")
        : undefined;
    },
  };
  async function target(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const input = new FormData(form);
    setBusy(true);
    try {
      await request("/ai/targets", session?.access_token, {
        method: "POST",
        body: JSON.stringify({
          id: input.get("id"),
          url: input.get("url"),
          authorized: input.get("authorized") === "on",
        }),
      });
      form.reset();
      targets.reload();
      setNotice(
        tr(
          "目标已登记；该授权有效期为 30 天，首版限制为单并发、小规模浏览器测试。",
        ),
      );
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  if (!allowed)
    return <p>{tr("只有空间管理员可以配置模型服务和测试授权。")}</p>;

  return (
    <>
      <SectionHeader area="settings"
        title={tr("AI 设置")}
        description={tr("管理模型连接、默认模型和授权测试目标。")}
        actions={
          <Link href="/ai-tests" className="button button-secondary">
            {tr("前往 AI 测试")}
          </Link>
        }
      />
      {providers.error ? (
        <ErrorState message={providers.error} retry={providers.reload} />
      ) : providers.data ? (
        <ModelConsole
          catalog={providers.data}
          service={service}
          loading={providers.loading}
        />
      ) : (
        <Loading />
      )}
      {notice ? (
        <p className="notice" role="status">
          {notice}
        </p>
      ) : null}
      <section className="card" style={{ marginTop: 20 }}>
        <div className="card-header">
          <h2>
            <Globe size={18} />
            {tr("授权测试目标")}
          </h2>
        </div>
        <div className="card-body">
          {targets.error ? (
            <ErrorState message={targets.error} retry={targets.reload} />
          ) : (
            targets.data.map((t) => (
              <div className="account-session" key={t.id}>
                <div>
                  <strong>{t.id}</strong>
                  <p>
                    {t.schemes.join("/")}://{t.host}:{t.ports.join(",")}
                    {tr("· 路径")}
                    {t.path_prefixes.join(",")}
                    {tr("· 到期")}
                    {formatTime(t.expires_at)}
                  </p>
                </div>
              </div>
            ))
          )}
          <form onSubmit={target} style={{ marginTop: 24 }}>
            <div className="form-row">
              <div className="form-field">
                <label htmlFor="target-name">{tr("目标标识")}</label>
                <input
                  id="target-name"
                  name="id"
                  pattern="[a-z][a-z0-9-]{1,60}"
                  placeholder="my-staging-app"
                  required
                />
              </div>
              <div className="form-field">
                <label htmlFor="target-url">
                  {tr("测试环境地址与路径范围")}
                </label>
                <input
                  id="target-url"
                  name="url"
                  type="url"
                  placeholder="https://staging.example.com/"
                  required
                />
                <p className="form-hint">
                  {tr("路径也限定了可测试范围；需要整站测试时填写站点根地址。")}
                </p>
              </div>
            </div>
            <label className="ai-checkbox">
              <input name="authorized" type="checkbox" required />
              {tr("我确认有权测试此目标，登记的是测试环境。")}
            </label>
            <button
              className="button button-secondary"
              disabled={busy}
              style={{ marginTop: 16 }}
            >
              {tr("登记授权目标")}
            </button>
          </form>
        </div>
      </section>
    </>
  );
}
