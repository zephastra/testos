export interface ModelConnection {
  id: string;
  name: string;
  model: string;
  base_url: string;
  has_key: boolean;
  is_default: boolean;
  revision?: string;
  max_output_tokens?: number;
}
export interface ModelCatalog {
  connections: ModelConnection[];
  encryption_ready: boolean;
  max_daily_plans?: number;
}
export interface ModelInput {
  name: string | null;
  model: string;
  base_url: string;
  api_key: string | null;
  clear_key: boolean;
  max_output_tokens?: number;
  max_daily_plans?: number;
}
export type Operation = "test" | "default" | "remove";
export interface ModelService {
  scope: "device" | "workspace";
  save: (id: string | undefined, input: ModelInput) => Promise<string>;
  manage: (action: Operation, id: string) => Promise<{ model?: string }>;
  describeError?: (error: unknown) => string | undefined;
}
