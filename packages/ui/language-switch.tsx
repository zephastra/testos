"use client";
import { Languages } from "lucide-react";
import { useLocale, type Locale } from "@testos/i18n";
export function LanguageSwitch(){const {locale,setLocale}=useLocale();return <label className="os-language"><Languages size={16}/><select aria-label="Language / 语言" value={locale} onChange={e=>setLocale(e.target.value as Locale)}><option value="zh-CN">中文</option><option value="en-US">English</option></select></label>;}
