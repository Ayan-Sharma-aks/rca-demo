"""
RCA Demo Backend — Flask app
Receives logs from GitHub Actions and returns mock RCA JSON.
No Claude API key needed for testing the GitHub Actions flow.
"""

from flask import Flask, request, jsonify
from datetime import datetime
import base64
import json
import os

app = Flask(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
API_KEY = os.environ.get("RCA_API_KEY", "demo-key-123")
PORT    = int(os.environ.get("PORT", 5000))

# ── Mock RCA responses keyed by failure type ──────────────────────────────────
MOCK_RCA = {
    "oom": {
        "failure_category": "OOM",
        "root_cause": (
            "Java heap space exhausted during test execution. "
            "The JVM ran out of memory while processing a 2.4 GB dataset in "
            "DataProcessorTest because -Xmx was not configured and GC overhead "
            "exceeded 89% before the crash."
        ),
        "confidence": 0.93,
        "severity": "critical",
        "affected_component": "DataProcessor — testBulkProcessing()",
        "fix_recommendations": [
            {
                "action": "Increase JVM heap size with -Xmx flag",
                "priority": "high",
                "code_snippet": "export JAVA_OPTS='-Xmx4g -Xms2g'"
            },
            {
                "action": "Add -Xmx to GitHub Actions env block",
                "priority": "high",
                "code_snippet": "env:\n  JAVA_OPTS: '-Xmx4g'"
            },
            {
                "action": "Stream large datasets instead of loading into memory",
                "priority": "medium",
                "code_snippet": None
            }
        ],
        "similar_patterns": [
            "Heap exhaustion during bulk data processing",
            "JVM memory limit mismatch with dataset size"
        ]
    },

    "timeout": {
        "failure_category": "Timeout",
        "root_cause": (
            "Database connection pool exhausted after 30 s timeout. "
            "All 5 HikariCP connections were held by long-running queries "
            "on the orders table, which lacks an index on user_id, causing "
            "full table scans taking >30 s."
        ),
        "confidence": 0.89,
        "severity": "high",
        "affected_component": "UserService — getOrderHistory()",
        "fix_recommendations": [
            {
                "action": "Add database index on orders.user_id",
                "priority": "high",
                "code_snippet": "CREATE INDEX idx_orders_user_id ON orders(user_id);"
            },
            {
                "action": "Increase HikariCP pool size from 5 to 20",
                "priority": "high",
                "code_snippet": "spring.datasource.hikari.maximum-pool-size=20"
            },
            {
                "action": "Set query timeout to prevent pool starvation",
                "priority": "medium",
                "code_snippet": "spring.datasource.hikari.connection-timeout=10000"
            }
        ],
        "similar_patterns": [
            "Connection pool exhaustion under load",
            "Missing database index causing slow queries"
        ]
    },

    "config": {
        "failure_category": "Config",
        "root_cause": (
            "Missing required environment variables DATABASE_URL and REDIS_URL "
            "caused Spring application context to fail on startup. "
            "The variables were defined in local .env but never added to "
            "GitHub Actions secrets."
        ),
        "confidence": 0.97,
        "severity": "high",
        "affected_component": "ApplicationContext — DatabaseConfig.dataSource()",
        "fix_recommendations": [
            {
                "action": "Add DATABASE_URL to GitHub Actions secrets",
                "priority": "high",
                "code_snippet": (
                    "# In workflow YAML:\n"
                    "env:\n"
                    "  DATABASE_URL: ${{ secrets.DATABASE_URL }}"
                )
            },
            {
                "action": "Add REDIS_URL to GitHub Actions secrets",
                "priority": "high",
                "code_snippet": (
                    "env:\n"
                    "  REDIS_URL: ${{ secrets.REDIS_URL }}"
                )
            },
            {
                "action": "Add startup config validation with helpful error messages",
                "priority": "medium",
                "code_snippet": None
            }
        ],
        "similar_patterns": [
            "Missing CI environment variable",
            "Config drift between local and CI environments"
        ]
    },

    "null_pointer": {
        "failure_category": "Logic",
        "root_cause": (
            "NullPointerException in PaymentService.processRefund() — "
            "OrderRepository.findById() returned null for a soft-deleted order "
            "(ORD-78234). The service accessed order.getAmount() without a null "
            "guard, assuming the order always exists."
        ),
        "confidence": 0.86,
        "severity": "critical",
        "affected_component": "PaymentService — processRefund()",
        "fix_recommendations": [
            {
                "action": "Use Optional<Order> in getOrderById() to force null handling",
                "priority": "high",
                "code_snippet": "Optional<Order> order = orderRepo.findById(orderId);"
            },
            {
                "action": "Throw a domain exception for missing orders",
                "priority": "high",
                "code_snippet": (
                    "Order order = orderRepo.findById(id)\n"
                    "    .orElseThrow(() -> new OrderNotFoundException(id));"
                )
            },
            {
                "action": "Add test case covering refund on a deleted order",
                "priority": "medium",
                "code_snippet": None
            }
        ],
        "similar_patterns": [
            "Null object reference on soft-deleted entity",
            "Missing null guard on repository fetch"
        ]
    },

    "dependency": {
        "failure_category": "Dependency",
        "root_cause": (
            "Maven resolved jackson-databind:2.13.4 (from spring-boot-starter:3.0.1) "
            "instead of the explicitly requested 2.14.0. At runtime the application "
            "called a method introduced in 2.14.x, causing NoSuchMethodError and "
            "ClassNotFoundException."
        ),
        "confidence": 0.91,
        "severity": "medium",
        "affected_component": "Build — JacksonConfig.objectMapper()",
        "fix_recommendations": [
            {
                "action": "Explicitly pin jackson-databind version in pom.xml",
                "priority": "high",
                "code_snippet": "<jackson.version>2.15.2</jackson.version>"
            },
            {
                "action": "Run dependency tree to confirm resolution",
                "priority": "high",
                "code_snippet": "mvn dependency:tree -Dverbose | grep jackson"
            },
            {
                "action": "Use Spring Boot BOM to manage transitive versions",
                "priority": "medium",
                "code_snippet": None
            }
        ],
        "similar_patterns": [
            "Jackson version conflict with Spring Boot BOM",
            "Transitive dependency version mismatch at runtime"
        ]
    }
}

# ── Keyword-based failure detector ───────────────────────────────────────────
KEYWORDS = {
    "oom":          ["outofmemoryerror", "heap space", "gc overhead", "java heap"],
    "timeout":      ["timed out", "timeout", "connection refused", "pool exhausted", "hikaricp"],
    "config":       ["environment variable", "configuration", "beancreat", "datasource", "missing"],
    "null_pointer": ["nullpointerexception", "null pointer", "cannot invoke", "is null"],
    "dependency":   ["classnotfoundexception", "nosuchmethoderror", "dependency", "maven"],
}

def detect_failure_type(log: str) -> str:
    log_lower = log.lower()
    for ftype, kws in KEYWORDS.items():
        if any(kw in log_lower for kw in kws):
            return ftype
    return "oom"  # default fallback


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "service": "RCA Demo Backend",
        "version": "1.0.0",
        "endpoints": {
            "POST /api/analyze": "Submit logs for RCA analysis",
            "GET  /api/health":  "Health check"
        }
    })


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "RCA Demo Backend", "time": datetime.utcnow().isoformat() + "Z"})


@app.route("/api/analyze", methods=["POST"])
def analyze():
    # ── Auth ──────────────────────────────────────────────────────────────────
    auth_header = request.headers.get("Authorization", "")
    if auth_header != f"Bearer {API_KEY}":
        print(f"[WARN] Unauthorized request from {request.remote_addr}")
        return jsonify({"error": "Unauthorized — check RCA_API_KEY secret"}), 401

    # ── Parse body ────────────────────────────────────────────────────────────
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Request body must be JSON"}), 400

    run_id    = data.get("run_id", "unknown")
    job_name  = data.get("job_name", "unknown")
    platform  = data.get("platform", "unknown")
    repo      = data.get("repository", "unknown")
    logs_b64  = data.get("logs_b64", "")

    if not logs_b64:
        return jsonify({"error": "logs_b64 field is required"}), 400

    # ── Decode logs ───────────────────────────────────────────────────────────
    try:
        log_content = base64.b64decode(logs_b64).decode("utf-8")
    except Exception as e:
        return jsonify({"error": f"Invalid base64 in logs_b64: {e}"}), 400

    # ── Detect failure type and look up mock RCA ───────────────────────────────
    failure_type = detect_failure_type(log_content)
    rca = dict(MOCK_RCA.get(failure_type, MOCK_RCA["oom"]))  # shallow copy

    # ── Enrich with request context ───────────────────────────────────────────
    rca["run_id"]            = run_id
    rca["job_name"]          = job_name
    rca["platform"]          = platform
    rca["repository"]        = repo
    rca["detected_type"]     = failure_type
    rca["log_lines_analyzed"] = len(log_content.splitlines())
    rca["analyzed_at"]       = datetime.utcnow().isoformat() + "Z"

    # ── Console log ───────────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"  RCA Analysis — {rca['analyzed_at']}")
    print(f"  Run ID    : {run_id}")
    print(f"  Job       : {job_name}")
    print(f"  Repo      : {repo}")
    print(f"  Detected  : {failure_type}")
    print(f"  Category  : {rca['failure_category']}")
    print(f"  Severity  : {rca['severity']}")
    print(f"  Confidence: {rca['confidence']}")
    print(f"  Root Cause: {rca['root_cause'][:80]}...")
    print(f"{'='*60}\n")

    return jsonify(rca), 200


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"\nRCA Demo Backend starting on port {PORT}")
    print(f"API Key : {API_KEY}")
    print(f"Endpoints: POST /api/analyze | GET /api/health\n")
    app.run(host="0.0.0.0", port=PORT, debug=True)
