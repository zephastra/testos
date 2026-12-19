import type { TourPort } from "@testos/platform/ui-tour";
import { translate as tr } from "@testos/i18n";
export const localPort: TourPort = async (req, code) => {
  const res = await fetch("http://127.0.0.1:17878/tour", {
    method: "POST",
    credentials: "omit",
    redirect: "error",
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + code,
    },
    body: JSON.stringify(req),
  }).catch(() => {
    throw Error(tr("请启动本机执行器并核对来源地址"));
  });
  if (!res.ok)
    throw Error(
      tr(res.status === 403 ? "配对码无效" : "请核对地址、计划和本机模型配置"),
    );
  return res.json();
};
