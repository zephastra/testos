"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, request } from "./api";
import { useAuth } from "@/components/providers";
export function useData<T>(path: string | null, emptyValue: T, pollMs?: number, preserveOnReload = false) {
    useLocale();
    const { session, loading: authLoading } = useAuth();
    const empty = useRef(emptyValue);
    const previousToken = useRef<string | undefined>(undefined);
    const previousPath = useRef<string | null>(null);
    const [data, setData] = useState<T>(emptyValue);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [revision, setRevision] = useState(0);
    const reload = useCallback(() => setRevision(v => v + 1), []);
    useEffect(() => {
        if (authLoading)
            return;
        if (!preserveOnReload || previousToken.current !== session?.access_token || previousPath.current !== path)
            setData(empty.current);
        previousToken.current = session?.access_token;
        previousPath.current = path;
        setError(null);
        if (!session || !path) {
            setLoading(false);
            return;
        }
        const resourcePath = path;
        setLoading(true);
        const controller = new AbortController();
        let active = true;
        let pending = false;
        const load = async () => {
            if (pending)
                return;
            pending = true;
            try {
                const result = await request<T>(resourcePath, session.access_token, { signal: controller.signal });
                if (active) {
                    setData(result);
                    setError(null);
                }
            }
            catch (cause) {
                if (active && !(cause instanceof DOMException && cause.name === "AbortError")) {
                    setData(empty.current);
                    setError(cause instanceof Error ? cause.message : tr("连接失败"));
                    if (cause instanceof ApiError && cause.status === 401) {
                        window.localStorage.removeItem("testos.session");
                        window.location.assign("/login");
                    }
                }
            }
            finally {
                pending = false;
                if (active)
                    setLoading(false);
            }
        };
        void load();
        const timer = pollMs ? window.setInterval(() => void load(), pollMs) : undefined;
        return () => { active = false; controller.abort(); if (timer)
            window.clearInterval(timer); };
    }, [path, session, authLoading, pollMs, revision, preserveOnReload]);
    return { data, loading, error, reload };
}
