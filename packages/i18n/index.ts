"use client";
import {useEffect,useSyncExternalStore} from "react";
import messages from "./messages/en";
export type Locale="zh-CN"|"en-US";
const eventName="testos-language";
let activeLocale:Locale="zh-CN";
function snapshot():Locale{if(typeof window==="undefined")return "zh-CN";try{return localStorage.getItem("testos.locale")==="en-US"?"en-US":"zh-CN";}catch{return "zh-CN";}}
function subscribe(listener:()=>void){const storage=()=>{activeLocale=snapshot();listener();};window.addEventListener(eventName,listener);window.addEventListener("storage",storage);return()=>{window.removeEventListener(eventName,listener);window.removeEventListener("storage",storage);};}
export function setLocale(value:Locale){activeLocale=value;try{localStorage.setItem("testos.locale",value);}catch{}window.dispatchEvent(new Event(eventName));}
export function translate(source:string,values:unknown[]=[]):string{const text=activeLocale==="en-US"?(messages[source]??source):source;return text.replace(/\{(\d+)\}/g,(_,index)=>String(values[Number(index)]??""));}
export function useLocale(){const locale=useSyncExternalStore(subscribe,()=>activeLocale,()=>"zh-CN" as Locale);useEffect(()=>{const saved=snapshot();if(saved!==activeLocale){activeLocale=saved;window.dispatchEvent(new Event(eventName));}document.documentElement.lang=locale;document.title=locale==="en-US"?"TestOS · Testing workspace":"TestOS · 测试工作空间";},[locale]);return {locale,setLocale};}
