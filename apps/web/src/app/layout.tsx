import type { Metadata } from "next";
import "./globals.css";
import "./themes.css";
import { ThemeController } from "@/components/theme-controller";
import { Providers } from "@/components/providers";
import { Shell } from "@/components/shell";

export const metadata: Metadata = {
  title: "TestOS · 测试操作系统",
  description: "AI 执行测试劳动，TestOS 管理秩序，人类拥有最终裁决权。",
  icons: { icon: "/favicon.svg" },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: `(function(){var p="system";try{var s=localStorage.getItem("testos.theme");if(s==="light"||s==="dark")p=s;}catch(e){}var t=p==="system"?(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"):p;var r=document.documentElement;r.dataset.themePreference=p;r.dataset.theme=t;r.style.colorScheme=t;})();` }}/></head>
      <body>
        <ThemeController/>
        <Providers>
          <Shell>{children}</Shell>
        </Providers>
      </body>
    </html>
  );
}
