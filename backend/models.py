from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator


class ProviderConfig(BaseModel):
    base_url: str = Field(default="https://api.openai.com/v1", max_length=500)
    model: str = Field(default="gpt-4o-mini", min_length=1, max_length=150)
    api_key: SecretStr = Field(default=SecretStr(""), max_length=1000)


class RunRequest(BaseModel):
    scenario_id: str | None = None
    title: str = Field(default="Custom incident", min_length=1, max_length=120)
    code: str = Field(default="", max_length=30000)
    tests: str = Field(default="", max_length=20000)
    logs: str = Field(default="", max_length=15000)
    language: Literal["python", "javascript"] = "python"
    mode: Literal["deterministic", "byok"] = "deterministic"
    provider: ProviderConfig | None = None

    @model_validator(mode="after")
    def custom_has_evidence(self):
        if not self.scenario_id and (not self.code.strip() or not self.tests.strip()):
            raise ValueError(
                "Custom incidents require source code and independent pytest tests"
            )
        return self


class Incident(BaseModel):
    title: str
    category: Literal["security", "reliability", "validation", "unknown"]
    language: str
    summary: str
    exception: str | None = None
    failing_tests: list[str] = Field(default_factory=list)
    affected_lines: list[int] = Field(default_factory=list)


class Finding(BaseModel):
    rule: str
    severity: Literal["critical", "high", "medium", "low"]
    line: int
    message: str
    evidence: str


class AuditResult(BaseModel):
    findings: list[Finding]
    root_cause: str


class PatchProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=40000)
    rationale: str = Field(min_length=1, max_length=3000)
    risk_score: float = Field(ge=0, le=1)


class Verification(BaseModel):
    passed: bool
    exit_code: int
    output: str
    duration_ms: int
    phase: str
    timed_out: bool = False
    tests_passed: int = 0
    tests_failed: int = 0
    tests_skipped: int = 0
