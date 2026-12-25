"use client";
import {useProjects} from "@testos/features/project-space";
import { TourArchive } from "@testos/features/ui-studio";
import { useAuth, hasRole } from "@/components/providers";
import { localPort } from "../regressions/ui-port";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Gauge } from "lucide-react";
export default function RunsPage() {
  useLocale();
  const project=useProjects();
  const issues=usePathname()==="/issues";
  const {session}=useAuth();
  return <>
      {!project.id&&!issues && hasRole(session?.roles ?? [], ["owner","admin","operator"]) &&
        <TourArchive key={JSON.stringify([session?.tenant_id,session?.principal_id])} paired port={localPort} />}
      <div className="px-actions"><Link href="/regressions" className="button button-secondary">{tr("回归与版本对比")}</Link>
      <Link href="/scenarios" className="button button-secondary"><Gauge size={15}/>{tr("从场景发起")}</Link></div>
    </>;
}
