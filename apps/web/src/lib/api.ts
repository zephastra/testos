import { translate as tr, useLocale } from "@/lib/i18n";
import type { LoginResponse } from "./types";
export const API_URL = process.env.NEXT_PUBLIC_TESTOS_API_URL ?? "http://localhost:8000";
export class ApiError extends Error {
    constructor(message: string, public readonly status: number) {
        super(message);
        this.name = "ApiError";
    }
}
export async function request<T>(path: string, token?: string | null, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Content-Type", "application/json");
    if (token)
        headers.set("Authorization", `Bearer ${token}`);
    const response = await fetch(`${API_URL}${path}`, {
        ...init,
        headers,
        cache: "no-store",
    });
    if (!response.ok) {
        let detail = tr("请求失败（{0}）", [response.status]);
        try {
            const body = (await response.json()) as {
                detail?: string;
            };
            if (body.detail)
                detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
        }
        catch {
            // Keep the status-based message for non-JSON errors.
        }
        throw new ApiError(detail, response.status);
    }
    if (response.status === 204)
        return undefined as T;
    return (await response.json()) as T;
}
export async function login(email: string, password: string, tenantId: string): Promise<LoginResponse> {
    return request<LoginResponse>("/auth/login", null, {
        method: "POST",
        body: JSON.stringify({ email, password, tenant_id: tenantId }),
    });
}
