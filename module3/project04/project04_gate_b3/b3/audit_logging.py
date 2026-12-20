"""Route audit loggers to stdout (CloudWatch via awslogs). Student fix, see B2-F3 / A3-F1.

Only the audit loggers are raised to INFO. httpx is pinned at WARNING explicitly: the MCP SDK's
MCPServer(log_level="INFO" default) configures the root logger at INFO when gateway.server is imported,
which would otherwise send httpx request lines (internal URLs with account numbers, A4-F3) to CloudWatch.
Call this after importing gateway.server.
"""
import logging
import sys

AUDIT_LOGGERS = ("seir.security.audit", "gate_b2")
QUIET_LOGGERS = ("httpx", "httpcore")


def configure_audit_logging():
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    for name in AUDIT_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers[:] = [handler]
        logger.setLevel(logging.INFO)
        logger.propagate = False
