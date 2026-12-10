from enum import Enum

# Preserve the original str() behavior for existing enum clients.


class ExecutionStatus(str, Enum):  # noqa: UP042
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"
    UNKNOWN = "UNKNOWN"


class Validity(str, Enum):  # noqa: UP042
    VALID = "VALID"
    INVALID = "INVALID"
    INCONCLUSIVE = "INCONCLUSIVE"


class Outcome(str, Enum):  # noqa: UP042
    PASS = "PASS"
    FAIL = "FAIL"
    NOT_ASSESSED = "NOT_ASSESSED"


class ReleaseDecision(str, Enum):  # noqa: UP042
    RELEASE = "RELEASE"
    BLOCK = "BLOCK"
    WAIVED = "WAIVED"
    UNDECIDED = "UNDECIDED"


class ScenarioKind(str, Enum):  # noqa: UP042
    PERFORMANCE = "performance"
    UNIT = "unit"
    HARDWARE = "hardware"


class OracleSourceKind(str, Enum):  # noqa: UP042
    HUMAN_SPEC = "human_spec"
    CONTRACT = "contract"
    PROPERTY = "property"
    DIFFERENTIAL = "differential"
    REFERENCE_IMPL = "reference_impl"
    OBSERVED_BEHAVIOR = "observed_behavior"


class ComparisonResult(str, Enum):  # noqa: UP042
    REGRESSION = "REGRESSION"
    NO_REGRESSION = "NO_REGRESSION"
    INCONCLUSIVE = "INCONCLUSIVE"


class TenantStatus(str, Enum):  # noqa: UP042
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class PrincipalKind(str, Enum):  # noqa: UP042
    HUMAN = "HUMAN"
    AGENT = "AGENT"
    SERVICE = "SERVICE"


class PrincipalStatus(str, Enum):  # noqa: UP042
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class ResourceKind(str, Enum):  # noqa: UP042
    REGRESSION = "REGRESSION"
    INTEGRATION_TOKEN = "INTEGRATION_TOKEN"
    SCENARIO = "SCENARIO"
    RUN = "RUN"
    REPORT = "REPORT"
    ARTIFACT = "ARTIFACT"
    EXPERIMENT = "EXPERIMENT"
    AUDIT_EVENT = "AUDIT_EVENT"
    WORKSPACE = "WORKSPACE"
    PROJECT = "PROJECT"
    APPROVAL = "APPROVAL"
    TOOL_EXECUTION = "TOOL_EXECUTION"
    REQUIREMENT = "REQUIREMENT"
    TEST_CASE = "TEST_CASE"
    DATASET = "DATASET"
    DRIVER = "DRIVER"
    USER="USER"
    AI_TASK="AI_TASK"
    AI_PROVIDER="AI_PROVIDER"
    TARGET_AUTHORIZATION="TARGET_AUTHORIZATION"


class Permission(str, Enum):  # noqa: UP042
    SCENARIO_CREATE = "SCENARIO_CREATE"
    SCENARIO_READ = "SCENARIO_READ"
    RUN_SUBMIT = "RUN_SUBMIT"
    RUN_READ = "RUN_READ"
    REPORT_READ = "REPORT_READ"
    AUDIT_READ = "AUDIT_READ"
    ACCESS_MANAGE = "ACCESS_MANAGE"
    MEMBER_MANAGE = "MEMBER_MANAGE"
    TENANT_MANAGE = "TENANT_MANAGE"
    WORKSPACE_MANAGE = "WORKSPACE_MANAGE"
    APPROVAL_DECIDE = "APPROVAL_DECIDE"
    AUDIT_VERIFY = "AUDIT_VERIFY"
    DRIVER_READ = "DRIVER_READ"
    DRIVER_MANAGE = "DRIVER_MANAGE"


class AccessDecision(str, Enum):  # noqa: UP042
    ALLOW = "ALLOW"
    DENY = "DENY"


class CapabilityLevel(str, Enum):  # noqa: UP042
    ALLOW = "ALLOW"
    ASK_FIRST = "ASK_FIRST"
    BLOCK = "BLOCK"


class AgentCapability(str, Enum):  # noqa: UP042
    SCENARIO_DRAFT = "SCENARIO_DRAFT"
    SCENARIO_READ = "SCENARIO_READ"
    RUN_SUBMIT = "RUN_SUBMIT"
    REPORT_READ = "REPORT_READ"
    ORACLE_CHANGE = "ORACLE_CHANGE"
    APPROVAL_DECIDE = "APPROVAL_DECIDE"
    PERMISSION_CHANGE = "PERMISSION_CHANGE"
    EVIDENCE_DELETE = "EVIDENCE_DELETE"
    PRODUCTION_EXECUTE = "PRODUCTION_EXECUTE"
    SECRET_READ = "SECRET_READ"
    WAIVER = "WAIVER"


class ApprovalStatus(str, Enum):  # noqa: UP042
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CONSUMED = "CONSUMED"


class AgentActionOutcome(str, Enum):  # noqa: UP042
    ALLOW = "ALLOW"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"
    DENY = "DENY"
