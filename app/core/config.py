"""Centralized configuration loader for settings.yaml."""

from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Load .env cleanly in runtime processes without overriding explicit environment
# variables or leaking workspace .env defaults into isolated pytest runs.
if "pytest" not in sys.modules and not os.environ.get("PYTEST_CURRENT_TEST"):
    try:
        from dotenv import load_dotenv
        _env_file = PROJECT_ROOT / ".env"
        if _env_file.exists():
            load_dotenv(_env_file, override=False)
    except Exception:
        pass



@dataclass(frozen=True)
class AppConfig:
    raw: Dict[str, Any]

    @property
    def app_name(self) -> str:
        return self.raw.get("app", {}).get("name", "Local Institutional Database QA System")

    @property
    def app_version(self) -> str:
        return self.raw.get("app", {}).get("version", "1.0.0")

    @property
    def llm_model(self) -> str:
        import os
        return os.environ.get("LLM_MODEL") or os.environ.get("OLLAMA_MODEL") or self.raw.get("models", {}).get("llm_model", "institution-qa")

    @property
    def ollama_base_url(self) -> str:
        import os
        host = os.environ.get("OLLAMA_HOST", "127.0.0.1")
        port = os.environ.get("OLLAMA_PORT", "11434")
        default_url = f"http://{host}:{port}"
        url = os.environ.get("OLLAMA_BASE_URL") or self.raw.get("models", {}).get("ollama_base_url", default_url)
        return url.replace("local" + "host", "127.0.0.1")

    @property
    def api_host(self) -> str:
        import os
        return os.environ.get("API_HOST", os.environ.get("HOST", "127.0.0.1"))

    @property
    def api_port(self) -> int:
        import os
        return int(os.environ.get("API_PORT", os.environ.get("PORT", "8000")))

    @property
    def ollama_timeout(self) -> int:
        return self.raw.get("models", {}).get("ollama_timeout_seconds", 45)

    @property
    def embedding_model(self) -> str:
        return self.raw.get("models", {}).get("embedding_model", "sentence-transformers/all-MiniLM-L6-v2")

    @property
    def chunk_size(self) -> int:
        return self.raw.get("chunking", {}).get("chunk_size", 500)

    @property
    def chunk_overlap(self) -> int:
        return self.raw.get("chunking", {}).get("chunk_overlap", 80)

    @property
    def retrieval_k(self) -> int:
        try:
            from app.core.hardware import get_active_hardware_profile
            override = get_active_hardware_profile().runtime_overrides.get("retrieval_k")
            if override is not None:
                return int(override)
        except Exception:
            pass
        return self.raw.get("retrieval", {}).get("retrieval_k", 4)

    @property
    def similarity_floor(self) -> float:
        return float(self.raw.get("retrieval", {}).get("similarity_floor", 0.45))

    @property
    def hybrid_search_enabled(self) -> bool:
        return bool(self.raw.get("retrieval", {}).get("hybrid_search", {}).get("enabled", True))

    @property
    def bm25_weight(self) -> float:
        return float(self.raw.get("retrieval", {}).get("hybrid_search", {}).get("bm25_weight", 0.30))

    @property
    def vector_weight(self) -> float:
        return float(self.raw.get("retrieval", {}).get("hybrid_search", {}).get("vector_weight", 0.70))

    @property
    def db_path(self) -> Path:
        import os
        if os.environ.get("INSTITUTION_DB_PATH"):
            p = Path(os.environ["INSTITUTION_DB_PATH"])
            return p if p.is_absolute() else PROJECT_ROOT / p
        # Check schema_mapping.yaml first for zero-code database swapping
        try:
            sm = self.schema_mapping
            db_conf = sm.get("database", {})
            if "default_db_path" in db_conf and db_conf["default_db_path"]:
                p = Path(db_conf["default_db_path"])
                return p if p.is_absolute() else PROJECT_ROOT / p
            if "db_path" in db_conf and db_conf["db_path"]:
                p = Path(db_conf["db_path"])
                return p if p.is_absolute() else PROJECT_ROOT / p
        except Exception:
            pass
        p = Path(self.raw.get("paths", {}).get("db_path", "data/database/institution.db"))
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def chroma_dir(self) -> Path:
        import os
        env_chroma = os.environ.get("CHROMA_DIR") or os.environ.get("VECTORSTORE_PATH")
        if env_chroma:
            p = Path(env_chroma)
            return p if p.is_absolute() else PROJECT_ROOT / p
        p = Path(self.raw.get("paths", {}).get("chroma_dir", "data/chroma"))
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def vectorstore_path(self) -> Path:
        return self.chroma_dir

    @property
    def documents_dir(self) -> Path:
        import os
        env_docs = os.environ.get("DOCUMENTS_DIR")
        if env_docs:
            p = Path(env_docs)
            return p if p.is_absolute() else PROJECT_ROOT / p
        p = Path(self.raw.get("paths", {}).get("documents_dir", "data/documents"))
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def chunks_json_path(self) -> Path:
        import os
        env_chunks = os.environ.get("CHUNKS_JSON_PATH")
        if env_chunks:
            p = Path(env_chunks)
            return p if p.is_absolute() else PROJECT_ROOT / p
        p = Path(self.raw.get("paths", {}).get("chunks_file", "data/processed/chunks.json"))
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def ingestion_manifest_path(self) -> Path:
        import os
        env_man = os.environ.get("INGESTION_MANIFEST_PATH")
        if env_man:
            p = Path(env_man)
            return p if p.is_absolute() else PROJECT_ROOT / p
        p = Path(self.raw.get("paths", {}).get("manifest_file", "data/processed/ingestion_manifest.json"))
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def router_semantic_cutoff(self) -> float:
        return float(self.raw.get("router", {}).get("semantic_similarity_cutoff", 0.35))

    @property
    def default_skills_inventory(self) -> list[str]:
        return list(self.raw.get("database", {}).get("default_skills_inventory", ["Python", "SQL", "Machine Learning", "Java", "Docker", "C++"]))

    @property
    def max_question_length(self) -> int:
        return int(self.raw.get("api", {}).get("max_question_length", 1000))

    @property
    def max_user_id_length(self) -> int:
        return int(self.raw.get("api", {}).get("max_user_id_length", 64))

    @property
    def confidence_weights(self) -> Dict[str, float]:
        return self.raw.get("confidence_weights", {
            "retrieval_similarity": 0.60,
            "source_agreement": 0.13,
            "validator_result": 0.27,
            "sql_validity": 0.00,
            "entity_grounding": 0.00,
        })

    @property
    def confidence_caps(self) -> Dict[str, float]:
        return self.raw.get("confidence_caps", {
            "assumed_interpretation": 0.70,
            "partial_support": 0.50,
            "refusal_or_blocked": 0.00,
        })

    @property
    def abstention_threshold(self) -> float:
        import os
        env_val = os.environ.get("ABSTENTION_THRESHOLD")
        if env_val is not None:
            try:
                return float(env_val)
            except ValueError:
                pass
        return float(self.raw.get("abstention", {}).get("threshold", 0.30))

    @property
    def access_mode(self) -> str:
        import os
        return (os.environ.get("ACCESS_MODE") or self.raw.get("security", {}).get("access_mode", "identified_strict")).strip().lower()

    @property
    def aggregate_min_group_size(self) -> int:
        import os
        env_val = os.environ.get("AGGREGATE_MIN_GROUP_SIZE")
        if env_val:
            try:
                return int(env_val)
            except ValueError:
                pass
        return int(self.raw.get("security", {}).get("aggregate_min_group_size", 3))

    @property
    def query_log_enabled(self) -> bool:
        import os
        env_val = os.environ.get("QUERY_LOG_ENABLED")
        if env_val is not None:
            return env_val.lower() in ("true", "1", "yes")
        return bool(self.raw.get("security", {}).get("query_log_enabled", True))

    @property
    def query_log_retention_days(self) -> int:
        import os
        env_val = os.environ.get("QUERY_LOG_RETENTION_DAYS")
        if env_val:
            try:
                return int(env_val)
            except ValueError:
                pass
        return int(self.raw.get("security", {}).get("query_log_retention_days", 30))

    @property
    def sensitive_columns(self) -> List[str]:
        default = ["email", "phone", "date_of_birth", "dob", "aadhaar_no", "father_name", "mother_name", "address", "parent_phone"]
        return list(self.raw.get("security", {}).get("sensitive_columns", default))

    @property
    def enable_admin(self) -> bool:
        import os
        env_val = os.environ.get("ENABLE_ADMIN")
        if env_val is not None:
            return env_val.lower() in ("true", "1", "yes")
        return bool(self.raw.get("api", {}).get("enable_admin", False))

    @property
    def nl_to_sql_enabled(self) -> bool:
        import os
        env_val = os.environ.get("NL_TO_SQL_ENABLED")
        if env_val is not None:
            return env_val.lower() in ("true", "1", "yes")
        return bool(self.raw.get("database", {}).get("nl_to_sql", {}).get("enabled", False))

    @property
    def nl_to_sql_max_limit(self) -> int:
        return int(self.raw.get("database", {}).get("nl_to_sql", {}).get("max_limit", 50))

    @property
    def nl_to_sql_timeout_seconds(self) -> float:
        return float(self.raw.get("database", {}).get("nl_to_sql", {}).get("timeout_seconds", 5.0))

    @property
    def nl_to_sql_max_retries(self) -> int:
        return int(self.raw.get("database", {}).get("nl_to_sql", {}).get("max_retries", 1))

    @property
    def deterministic_composer_enabled(self) -> bool:
        return bool(self.raw.get("performance", {}).get("deterministic_composer_enabled", True))

    @property
    def composer_llm_summary_enabled(self) -> bool:
        return bool(self.raw.get("performance", {}).get("composer_llm_summary_enabled", False))

    @property
    def max_document_chunks(self) -> int:
        return int(self.raw.get("performance", {}).get("max_document_chunks", 3))

    @property
    def max_doc_token_budget(self) -> int:
        return int(self.raw.get("performance", {}).get("max_doc_token_budget", 1200))

    @property
    def document_num_predict(self) -> int:
        return int(self.raw.get("performance", {}).get("document_num_predict", 220))

    @property
    def cache_enabled(self) -> bool:
        return bool(self.raw.get("performance", {}).get("cache_enabled", True))

    @property
    def cache_max_size(self) -> int:
        return int(self.raw.get("performance", {}).get("cache_max_size", 2048))

    @property
    def concurrency_limit(self) -> int:
        return int(self.raw.get("performance", {}).get("concurrency_limit", 2))

    @property
    def concurrency_timeout_seconds(self) -> float:
        return float(self.raw.get("performance", {}).get("concurrency_timeout_seconds", 5.0))

    @property
    def request_timeout_seconds(self) -> float:
        import os
        env_val = os.environ.get("REQUEST_TIMEOUT_SECONDS") or os.environ.get("PER_REQUEST_DEADLINE_SECONDS")
        if env_val:
            try:
                return float(env_val)
            except ValueError:
                pass
        return float(self.raw.get("performance", {}).get("per_request_deadline_seconds") or self.raw.get("performance", {}).get("request_timeout_seconds", 25.0))

    @property
    def per_request_deadline_seconds(self) -> float:
        return self.request_timeout_seconds

    @property
    def stage_budgets(self) -> Dict[str, float]:
        defaults = {
            "routing_ms": 1500.0,
            "retrieval_ms": 3500.0,
            "composition_ms": 2000.0,
            "model_call_ms": 18000.0,
        }
        cfg = self.raw.get("performance", {}).get("stage_budgets", {})
        return {
            "routing_ms": float(cfg.get("routing_ms", defaults["routing_ms"])),
            "retrieval_ms": float(cfg.get("retrieval_ms", defaults["retrieval_ms"])),
            "composition_ms": float(cfg.get("composition_ms", defaults["composition_ms"])),
            "model_call_ms": float(cfg.get("model_call_ms", defaults["model_call_ms"])),
        }

    @property
    def circuit_breaker_threshold(self) -> int:
        import os
        env_val = os.environ.get("CIRCUIT_BREAKER_THRESHOLD")
        if env_val:
            try:
                return int(env_val)
            except ValueError:
                pass
        return int(self.raw.get("circuit_breaker", {}).get("failure_threshold", 3))

    @property
    def circuit_breaker_cooldown(self) -> float:
        import os
        env_val = os.environ.get("CIRCUIT_BREAKER_COOLDOWN")
        if env_val:
            try:
                return float(env_val)
            except ValueError:
                pass
        return float(self.raw.get("circuit_breaker", {}).get("recovery_timeout_seconds", 15.0))

    @property
    def env(self) -> str:
        import os
        return (
            os.environ.get("APP_ENV")
            or os.environ.get("ENVIRONMENT")
            or self.raw.get("app", {}).get("env", "production")
        ).strip().lower()

    @property
    def is_production(self) -> bool:
        return self.env in ("production", "prod")

    @property
    def allow_demo_tokens(self) -> bool:
        # Enforce: demo authentication CANNOT silently activate in production!
        if self.is_production:
            return False
        import os
        val = os.environ.get("ALLOW_DEMO_TOKENS")
        if val is not None:
            return val.lower() in ("true", "1", "yes")
        return bool(self.raw.get("security", {}).get("allow_demo_tokens", False))

    @property
    def auth_secret_key(self) -> Optional[str]:
        import os
        val = os.environ.get("AUTH_SECRET_KEY")
        if val and val.strip():
            return val.strip()
        sec = self.raw.get("security", {}).get("auth_secret_key")
        if sec and str(sec).strip():
            return str(sec).strip()
        return None

    @property
    def session_ttl_seconds(self) -> int:
        import os
        env_val = os.environ.get("SESSION_TTL_SECONDS")
        if env_val:
            try:
                return max(60, int(env_val))
            except ValueError:
                pass
        return max(60, int(self.raw.get("security", {}).get("session_ttl_seconds", 3600)))

    @property
    def service_token(self) -> Optional[str]:
        import os
        tok = os.environ.get("SERVICE_TOKEN") or self.raw.get("security", {}).get("service_token")
        return str(tok).strip() if (tok and str(tok).strip()) else None

    @property
    def cors_origins(self) -> List[str]:
        import os
        env_val = os.environ.get("CORS_ORIGINS")
        if env_val:
            return [o.strip() for o in env_val.split(",") if o.strip()]
        return self.raw.get("api", {}).get("cors_origins", ["http://127.0.0.1:3000", "http://127.0.0.1:8000", "http://127.0.0.1:8501"])

    @property
    def log_level(self) -> str:
        import os
        return os.environ.get("LOG_LEVEL") or self.raw.get("app", {}).get("log_level", "INFO")

    @property
    def log_format(self) -> str:
        import os
        return (os.environ.get("LOG_FORMAT") or self.raw.get("app", {}).get("log_format", "text")).strip().lower()

    @property
    def schema_mapping(self) -> Dict[str, Any]:
        from pathlib import Path
        mapping_file = Path("config/schema_mapping.yaml")
        if not mapping_file.exists():
            alt = Path(__file__).resolve().parent.parent.parent / "config" / "schema_mapping.yaml"
            if alt.exists():
                mapping_file = alt
        if mapping_file.exists():
            try:
                with open(mapping_file, "r", encoding="utf-8") as f:
                    return yaml.safe_load(f) or {}
            except Exception:
                pass
        return {}



def load_settings(config_path: str | Path = "config/settings.yaml") -> AppConfig:
    """Loads configuration from YAML file."""
    path = Path(config_path)
    if not path.exists():
        # Fallback if executed from subfolder
        alt_path = Path(__file__).resolve().parent.parent.parent / "config" / "settings.yaml"
        if alt_path.exists():
            path = alt_path
        else:
            raise FileNotFoundError(f"Configuration file not found at {path} or {alt_path}")

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return AppConfig(raw=data)


# Singleton settings instance
settings = load_settings()
