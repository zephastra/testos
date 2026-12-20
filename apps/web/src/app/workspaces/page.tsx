"use client";
import { Projects } from "@testos/features/catalog";
import { useProjects } from "@testos/features/project-space";
import { translate as tr, useLocale } from "@/lib/i18n";
import { FolderKanban, Network, Plus } from "lucide-react";
import { useState } from "react";
import { hasRole, useAuth } from "@/components/providers";
import { Badge, ErrorState, Modal, StatusBadge } from "@/components/ui";
import { request } from "@/lib/api";
import { useData } from "@/lib/use-data";
import type { Project, Workspace } from "@/lib/types";
export default function WorkspacesPage() {
  useLocale();
  const { session } = useAuth();
  const { port } = useProjects();
  const canManage = hasRole(session?.roles ?? [], ["owner"]);
  const workspaces = useData<Workspace[]>("/workspaces", []);
  const projects = useData<Project[]>("/projects", []);
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<"workspace" | "project">("workspace");
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setFormError(null);
    const form = new FormData(event.currentTarget);
    const payload = {
      id: String(form.get("id")),
      name: String(form.get("name")),
      ...(kind === "project"
        ? { workspace_id: String(form.get("workspace_id")) }
        : {}),
    };
    try {
      await request(
        kind === "workspace" ? "/workspaces" : "/projects",
        session?.access_token,
        { method: "POST", body: JSON.stringify(payload) },
      );
      port.refreshDirectory?.();
      workspaces.reload();
      projects.reload();
      setOpen(false);
    } catch (cause) {
      setFormError(cause instanceof Error ? cause.message : tr("创建失败"));
    } finally {
      setSaving(false);
    }
  }
  const allWorkspaces = workspaces.data;
  const allProjects = projects.data;
  return (
    <>
      <Projects
        title={tr("工作空间与项目")}
        description={tr(
          "用工作空间和项目组织测试资产；对象授权仍按具体资源执行，不因分组自动放行。",
        )}
        actions={
          canManage ? (
            <>
              <button
                className="button button-secondary"
                onClick={() => {
                  setKind("project");
                  setOpen(true);
                }}
              >
                <FolderKanban size={15} />
                {tr("新建项目")}
              </button>
              <button
                className="button button-primary"
                onClick={() => {
                  setKind("workspace");
                  setOpen(true);
                }}
              >
                <Plus size={15} />
                {tr("新建工作空间")}
              </button>
            </>
          ) : (
            <Badge tone="neutral">{tr("只读访问")}</Badge>
          )
        }
        loading={workspaces.loading || projects.loading}
        notice={
          <>
            {workspaces.error ? (
              <ErrorState
                message={workspaces.error}
                retry={workspaces.reload}
              />
            ) : null}
            {projects.error ? (
              <ErrorState message={projects.error} retry={projects.reload} />
            ) : null}
          </>
        }
        groups={allWorkspaces.map((w) => ({
          id: w.id,
          name: w.name,
          state: <StatusBadge status={w.status} />,
          projects: allProjects
            .filter((p) => p.workspace_id === w.id)
            .map((p) => ({
              id: p.id,
              name: p.name,
              action: <Badge tone="neutral">{tr("对象级授权")}</Badge>,
            })),
        }))}
      />
      <div className="notice" style={{ marginTop: 20 }}>
        <Network size={17} />
        <span>
          {tr(
            "项目和场景的关联将在后续版本开放；当前分组用于组织与检索，不替代现有 Scenario / Run 的对象授权。",
          )}
        </span>
      </div>
      <Modal
        open={open}
        title={kind === "workspace" ? tr("新建工作空间") : tr("新建项目")}
        onClose={() => setOpen(false)}
      >
        <form onSubmit={create}>
          <div className="modal-body">
            {formError ? <div className="error-state">{formError}</div> : null}
            <div className="form-field">
              <label>{tr("名称")}</label>
              <input
                name="name"
                required
                placeholder={
                  kind === "workspace"
                    ? tr("例如：平台核心服务")
                    : tr("例如：API 网关")
                }
              />
            </div>
            <div className="form-field">
              <label>ID</label>
              <input
                name="id"
                required
                pattern="[a-z0-9][a-z0-9-]+"
                placeholder="platform-core"
              />
            </div>
            {kind === "project" ? (
              <div className="form-field">
                <label>{tr("所属工作空间")}</label>
                <select name="workspace_id">
                  {allWorkspaces.map((workspace) => (
                    <option value={workspace.id} key={workspace.id}>
                      {workspace.name}
                    </option>
                  ))}
                </select>
              </div>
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
            <button className="button button-primary" disabled={saving}>
              {saving ? tr("正在创建…") : tr("确认创建")}
            </button>
          </div>
        </form>
      </Modal>
    </>
  );
}
