import { DriverCenter } from "@testos/features/catalog";
import { call } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";

export function DriversPage({ ui }: { ui: DesktopContext }) {
  return (
    <DriverCenter
      port={(req) => call("ui_tour", req)}
      openTeam={ui.teams ? () => ui.team("/drivers") : undefined}
    />
  );
}
