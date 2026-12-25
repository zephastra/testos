export type Role = "owner" | "admin" | "operator" | "viewer" | "agent";
export type RunState = "PENDING" | "RUNNING" | "COMPLETED" | "CANCELLED" | "ERROR" | "UNKNOWN";
export type Verdict = "PASS" | "FAIL" | "NOT_ASSESSED";

export interface LoginResponse extends Session {
  token_type: "Bearer";
}

export interface Session {
  access_token: string;
  expires_at: string;
  tenant_id: string;
  principal_id: string;
  display_name: string;
  roles: Role[];
}

interface PerformanceOperation {
    id: string;
    path: string;
    contains: string;
}

export interface Scenario {
  spec?: {
    test_cases?: VersionRef[];
    target_url: string;
    stages?: { duration: string; target: number }[];
    measurement?: { min_samples: number };
    slo?: { metric: string; expression: string }[];
    driver_options?: { operations?: PerformanceOperation[]; session_field?: string };
    [key: string]: unknown;
  };
  id: string;
  tenant_id: string;
  owner_principal_id: string;
  spec_hash: string;
  created_at: string;
  name?: string;
  target_url?: string;
  kind?: string;
}

export interface Run {
  config_hash: string;
  id: string;
  tenant_id: string;
  created_by: string;
  scenario_id: string;
  environment: string;
  execution_status: RunState;
  validity: "VALID" | "INVALID" | "INCONCLUSIVE";
  outcome: Verdict;
  release_decision: "RELEASE" | "BLOCK" | "WAIVED" | "UNDECIDED";
  started_at: string | null;
  finished_at: string | null;
  reasons: string[];
  evidence_refs: string[];
  execution_binding?: {driver_id:string;driver_version:string;engine_version:string;node_id:string;configuration_hash:string}|null;
}

export interface Approval {
  approval_id: string;
  request_hash: string;
  tenant_id: string;
  requester_principal_id: string;
  requested_at: string;
  expires_at: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED" | "CONSUMED";
  approved_by: string | null;
  approved_at: string | null;
  reason: string;
}

export interface Member {
  membership: {
    tenant_id: string;
    user_id: string;
    principal_id: string;
    roles: Role[];
    status: "ACTIVE" | "DISABLED";
  };
  user: {
    id: string;
    email: string;
    display_name: string;
    provider: "local" | "oidc";
    status: "ACTIVE" | "DISABLED";
  };
}

export interface AuditEvent {
  event_id: string;
  occurred_at: string;
  actor_principal_id: string;
  actor_kind: "HUMAN" | "AGENT" | "SERVICE";
  action: string;
  resource: { kind: string; id: string };
  decision: "ALLOW" | "DENY";
  reason: string;
  event_hash: string;
  previous_hash: string | null;
}

export interface Workspace {
  id: string;
  tenant_id: string;
  name: string;
  status: "ACTIVE" | "SUSPENDED";
}

export interface Project {
  id: string;
  tenant_id: string;
  workspace_id: string;
  name: string;
  status: "ACTIVE" | "SUSPENDED";
}

export interface OIDCStatus {
  provider: "oidc";
  configured: boolean;
  issuer: string | null;
  client_id: string | null;
  note: string;
}

export interface RunReport {data_lease?:{status:string;data:Record<string,unknown>;updated_at:string}|null; checks:{index:number;name:string;passed:boolean;details:Record<string,unknown>}[]; details:Record<string,unknown>; artifacts:Record<string,unknown>[]; traceability: {snapshot:Traceability["snapshot"];results:Traceability["results"]}|null; run: Run; observations: {metrics:Record<string,number>;request_count:number;achieved_rps:number|null} | null; summary:Record<string,unknown>; }

export interface VersionRef { id: string; version: number; }
export interface CriterionRef extends VersionRef { criterion_id: string; }
export interface RequirementData { code_scope?:{repository:string;paths:string[]}|null; id:string;title:string;description:string;source_kind:"human_spec"|"document"|"ai_inferred";source_ref:string;source_version:string;confirmed:boolean;criteria:{id:string;description:string}[]; }
export interface DatasetData { id:string;title:string;description:string;parameters:Record<string,string>;preparation:string;cleanup:string; }
export interface CaseCheck {kind?:string;step_index?:number;metric:string;expression:string;requirement:CriterionRef;}
export interface CaseData {id:string;title:string;preconditions:string;steps:string[];expected_result:string;dataset:VersionRef|null;checks:CaseCheck[];}
export interface TestAsset<T> {kind:string;id:string;version:number;tenant_id:string;owner_principal_id:string;created_at:string;content:T;}
export interface RequirementCoverage {requirement:TestAsset<RequirementData>;status:string;criteria:{id:string;description:string;status:string;checks:{case_id:string;case_version:number;run_id:string|null;status:string}[]}[];}
export interface Traceability {snapshot:{cases:TestAsset<CaseData>[];requirements:TestAsset<RequirementData>[];dataset:TestAsset<DatasetData>|null;preparation_confirmed_by:string|null;cleanup_status:string};results:{case_id:string;case_version:number;requirement:CriterionRef;metric:string;expression:string;outcome:string;validity:string;reasons:string[]}[];}

export interface DriverSettings {enabled:boolean;limits:{max_duration_seconds:number;max_concurrency:number;max_parallel_runs:number};}
export interface DriverInfo {installations?:DriverConnection[];manifest:{id:string;name:string;version:string;engine?:string;kinds:string[];capabilities?:Record<string,boolean>;scenario_schema?:unknown};settings:DriverSettings;availability:string;error?:string;nodes:{id:string;platform:string;online:boolean;heartbeat_at:string;manifest_version:string;probe:{available:boolean;version?:string;reason:string}}[];}
export interface DriverCheck {id:string;status:string;result:{available:boolean;reason:string;version?:string}|null;}

export interface DriverConnection {id:string;driver_id:string;node_id:string;version:string;revision:number;enabled:boolean;status:string;configuration:Record<string,string>;probe:{available:boolean;version?:string;reason:string}|null;online?:boolean;node_enabled?:boolean;usable?:boolean;task_id?:string;}
export interface ExecutionNode {id:string;name:string;attached:boolean;enabled:boolean;online:boolean;platform:string|null;heartbeat_at:string|null;drivers:{manifest:DriverInfo["manifest"];probe:{available:boolean;version?:string;reason:string}}[];connections:DriverConnection[];}
export interface DriverImpact {scenarios:string[];pending_runs:string[];running_runs:string[];historical_runs:number;other_connections:number;history_retained:boolean;}

export interface AIRequirement {id:string;title:string;source_quote:string;expected_result:string;}
export interface AIPlan {title:string;summary:string;requirements:AIRequirement[];cases:{id:string;title:string;requirement_id:string;steps:Record<string,unknown>[]}[];questions:string[];limitations:string[];data_effects:string;}
export interface AITask {id:string;status:string;created_at:string;data:{request:{goal:string;requirements:string;target_url:string;target:string;authorization:string;environment:string;data_mode:string;timeout_seconds:number};plan?:AIPlan;plan_hash?:string;error?:string;model:string;events:{stage:string;at:string;message:string}[];model_call?:{model:string;usage?:{total_tokens?:number};calls:number};runs:{id:string;plan_hash:string;approved_by:string;approved_at:string}[]};}
export interface AITarget {id:string;target:string;host:string;ports:number[];schemes:string[];path_prefixes:string[];expires_at:string;}
export interface AIConnections {
    encryption_ready: boolean;
    max_daily_plans: number;
    connections: {
        id: string;
        name: string;
        model: string;
        base_url: string;
        revision: string;
        max_output_tokens: number;
        has_key: boolean;
        is_default: boolean;
    }[];
}
export interface AIProvider {configured:boolean;encryption_ready:boolean;has_key:boolean;base_url?:string;model?:string;max_output_tokens?:number;max_daily_plans?:number;}
