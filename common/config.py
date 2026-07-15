"""Configuration loader — loads settings.yaml and all rule pack manifests."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from common.errors import ConfigError, RulePackError

# Resolve project root (three levels up from this file: common/ → archguard/ → src/ → project)
_SRC_DIR = Path(__file__).parent.parent.parent.parent
_PROJECT_ROOT = _SRC_DIR.parent


def _find_project_root() -> Path:
    """Walk up from cwd/this file looking for config/settings.yaml."""
    candidates = [
        _PROJECT_ROOT,
        Path.cwd(),
        Path.cwd().parent,
    ]
    env_root = os.environ.get("ARCHGUARD_ROOT")
    if env_root:
        candidates.insert(0, Path(env_root))
    for c in candidates:
        if (c / "config" / "settings.yaml").exists():
            return c
    # Fallback: use the computed project root even if file doesn't exist yet
    return _PROJECT_ROOT


def _load_yaml(path: Path) -> Dict[str, Any]:
    try:
        with open(path, "r") as fh:
            return yaml.safe_load(fh) or {}
    except FileNotFoundError:
        raise ConfigError(f"Configuration file not found: {path}")
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML parse error in {path}: {exc}")


class Settings:
    """Parsed application settings."""

    def __init__(self, data: Dict[str, Any]) -> None:
        self._data = data
        archguard = data.get("archguard", {})
        self.version: str = archguard.get("version", "0.1.0")
        self.log_level: str = archguard.get("log_level", "INFO")

        llm = data.get("llm", {})
        self.llm_provider: str = llm.get("provider", "anthropic")
        self.llm_model: str = llm.get("model", "claude-sonnet-4-6")
        self.llm_max_tokens: int = llm.get("max_tokens_per_call", 4096)
        self.llm_budget_tokens: int = llm.get("budget_tokens_per_review", 50000)
        self.llm_temperature: float = llm.get("temperature", 0.0)

        self.rule_pack_ids: List[str] = data.get("rule_packs", ["aws_well_architected"])

        scoring = data.get("scoring", {})
        self.weights_file: str = scoring.get("weights_file", "config/weights.yaml")

        reporting = data.get("reporting", {})
        self.output_format: str = reporting.get("output_format", "json")
        self.include_evidence: bool = reporting.get("include_evidence", True)
        self.include_controls: bool = reporting.get("include_controls", True)

    def raw(self) -> Dict[str, Any]:
        return self._data


class WeightsConfig:
    """Parsed scoring weights configuration."""

    def __init__(self, data: Dict[str, Any]) -> None:
        scoring = data.get("scoring", {})
        deductions = scoring.get("deductions", {})
        self.deductions: Dict[str, int] = {
            "CRITICAL": deductions.get("CRITICAL", 30),
            "HIGH": deductions.get("HIGH", 15),
            "MEDIUM": deductions.get("MEDIUM", 7),
            "LOW": deductions.get("LOW", 2),
            "INFO": deductions.get("INFO", 0),
        }
        self.domain_weights: Dict[str, float] = scoring.get("domain_weights", {})

        thresholds = data.get("verdict_thresholds", {})
        pass_cfg = thresholds.get("PASS", {})
        self.pass_min_score: int = pass_cfg.get("min_score", 80)
        self.pass_allow_critical: bool = pass_cfg.get("allow_critical", False)
        self.pass_allow_high: bool = pass_cfg.get("allow_high", False)

        pwc_cfg = thresholds.get("PASS_WITH_CONDITIONS", {})
        self.pwc_min_score: int = pwc_cfg.get("min_score", 60)
        self.pwc_allow_critical: bool = pwc_cfg.get("allow_critical", False)

        fail_cfg = thresholds.get("FAIL", {})
        self.fail_any_critical: bool = fail_cfg.get("any_critical", True)
        self.fail_min_score: int = fail_cfg.get("min_score_for_pass", 60)


class RulePack:
    """Parsed rule pack with all rules loaded from YAML files."""

    def __init__(self, pack_id: str, manifest: Dict[str, Any], rules: List[Dict[str, Any]]) -> None:
        self.pack_id: str = pack_id
        self.manifest: Dict[str, Any] = manifest
        self.rules: List[Dict[str, Any]] = rules


class Config:
    """Top-level configuration container."""

    def __init__(
        self,
        settings: Settings,
        weights: WeightsConfig,
        rule_packs: List[RulePack],
    ) -> None:
        self.settings = settings
        self.weights = weights
        self.rule_packs = rule_packs
        self._packs_by_id: Dict[str, RulePack] = {p.pack_id: p for p in rule_packs}

    def get_pack(self, pack_id: str) -> Optional[RulePack]:
        return self._packs_by_id.get(pack_id)

    def all_rules(self) -> List[Dict[str, Any]]:
        rules = []
        for pack in self.rule_packs:
            for rule in pack.rules:
                rule = dict(rule)
                rule["_pack_id"] = pack.pack_id
                rules.append(rule)
        return rules


def list_available_rule_packs(project_root: Optional[Path] = None) -> List[Dict[str, str]]:
    """List rule packs present under rule_packs/ (id, name, description) for UI selection."""
    root = project_root or _find_project_root()
    rule_packs_dir = root / "rule_packs"
    packs = []
    if not rule_packs_dir.exists():
        return packs
    for pack_dir in sorted(rule_packs_dir.iterdir()):
        manifest_path = pack_dir / "manifest.yaml"
        if manifest_path.exists():
            manifest = _load_yaml(manifest_path)
            packs.append({
                "pack_id": pack_dir.name,
                "name": manifest.get("name", pack_dir.name),
                "description": manifest.get("description", ""),
            })
    return packs


def _load_rule_pack(root: Path, pack_id: str) -> RulePack:
    pack_dir = root / "rule_packs" / pack_id
    manifest_path = pack_dir / "manifest.yaml"
    if not manifest_path.exists():
        raise RulePackError(f"Rule pack manifest not found: {manifest_path}")
    manifest = _load_yaml(manifest_path)
    rules: List[Dict[str, Any]] = []
    for rule_file in manifest.get("rule_files", []):
        rule_path = pack_dir / rule_file
        rule_data = _load_yaml(rule_path)
        for rule in rule_data.get("rules", []):
            rule = dict(rule)
            rule["_pillar"] = rule_data.get("pillar", "")
            rule["_pack_full_id"] = rule_data.get("pack_id", pack_id)
            rules.append(rule)
    return RulePack(pack_id=pack_id, manifest=manifest, rules=rules)


def load_config(
    project_root: Optional[Path] = None,
    pack_ids: Optional[List[str]] = None,
    custom_rules: Optional[List[Dict[str, Any]]] = None,
) -> Config:
    """Load all configuration from disk.

    Args:
        project_root: Override the project root path (useful in tests).
        pack_ids: Override which rule packs to load (defaults to settings.yaml's list).
            Lets a caller (e.g. the Streamlit UI) pick compliance packs like HIPAA/RBI
            per run instead of only the packs configured statically.
        custom_rules: Extra ad-hoc rule dicts (same schema as a rule_packs/*/*.yaml
            entry) to run alongside the selected packs, e.g. user-authored policies
            from the UI. Loaded as a synthetic "custom" pack.
    """
    root = project_root or _find_project_root()

    settings_path = root / "config" / "settings.yaml"
    settings = Settings(_load_yaml(settings_path))

    weights_path = root / settings.weights_file
    weights = WeightsConfig(_load_yaml(weights_path))

    selected_pack_ids = pack_ids if pack_ids is not None else settings.rule_pack_ids
    rule_packs: List[RulePack] = [_load_rule_pack(root, pid) for pid in selected_pack_ids]

    if custom_rules:
        rules = []
        for rule in custom_rules:
            rule = dict(rule)
            rule["_pillar"] = rule.get("_pillar", "custom")
            rule["_pack_full_id"] = "custom"
            rules.append(rule)
        rule_packs.append(RulePack(pack_id="custom", manifest={"pack_id": "custom", "name": "Custom Policies"}, rules=rules))

    return Config(settings=settings, weights=weights, rule_packs=rule_packs)
