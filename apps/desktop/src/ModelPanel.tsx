import { ModelConsole } from "@testos/features/model-console";
import type { ModelService, ModelCatalog } from "@testos/platform/models";
type LocalModel = {
  id: string;
  name?: string;
  model: string;
  url: string;
  hasKey: boolean;
};
export type LocalModels = {
  items: LocalModel[];
  active: string;
  savedId?: string;
};

export function ModelPanel({
  models,
  changed,
}: {
  models: LocalModels;
  changed: (next: LocalModels) => void;
}) {
  const invoke = (op: string, data: Record<string, unknown>) =>
    (window as any).__TAURI__.core.invoke("desktop", {
      request: { op, ...data },
    });
  const catalog: ModelCatalog = {
    encryption_ready: true,
    connections: models.items.map((m) => ({
      id: m.id,
      name: m.name || m.model,
      model: m.model,
      base_url: m.url,
      has_key: m.hasKey,
      is_default: m.id === models.active,
    })),
  };
  const service: ModelService = {
    scope: "device",
    async save(id, input) {
      const next: LocalModels = await invoke("models", {
        action: "save",
        id: id ?? "",
        name: input.name,
        model: input.model,
        url: input.base_url,
        secret: input.api_key ?? "",
        clear: input.clear_key,
      });
      changed(next);
      if (!next.savedId) throw new Error("Missing saved model ID");
      return next.savedId;
    },
    async manage(action, id) {
      if (action === "test") {
        await invoke("probe", { id });
        return { model: models.items.find((m) => m.id === id)?.model };
      }
      changed(await invoke("models", { action, id }));
      return {};
    },
  };
  return <ModelConsole service={service} catalog={catalog} />;
}
