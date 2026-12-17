import {useProjects} from "@testos/features/project-space";
import { PerformanceSeries } from "@testos/features/performance-series";
import { TourArchive } from "@testos/features/ui-studio";
import { call } from "./desktopRuntime";

import type { DesktopContext } from "./useDesktop";
export function HistoryPage({ ui }: { ui: DesktopContext }) {
  const {tab}=ui;
  const project=useProjects();
  const issues=tab===12;
  return (
    <>
      {!project.id&&!issues && <TourArchive key={tab} port={req => call("ui_tour", req)} />}
      {!project.id&&tab === 5 && <PerformanceSeries />}
    </>);
}
