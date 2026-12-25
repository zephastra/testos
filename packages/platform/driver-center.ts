import type { ReactNode } from "react";
export type LocalEngine = "playwright" | "k6" | "node";
export type EnginePackage = {
  version: string;
  sha: string;
  valid: boolean;
  installed: boolean;
};
export type EngineCatalog = {
  versions: EnginePackage[];
  active?: string;
  previous?: string;
  system?: boolean;
  bundled?: boolean;
  readonly?: boolean;
  present?: boolean;
  version?: string;
  executable?: string;
  configured?: boolean;
};
export type DriverRow = {
  id: string;
  name: string;
  kind: string;
  features: string[];
  installed: boolean;
  state: string;
  tone: string;
  version?: string;
  source: string;
  update?: boolean;
  check?: () => void;
};
export type DriverTeam = {
  rows: DriverRow[];
  available: DriverRow[];
  select: (id: string) => void;
  add?: (id?: string) => void;
  refresh: () => void;
  loading: boolean;
  actions: ReactNode;
  notice: ReactNode;
};
