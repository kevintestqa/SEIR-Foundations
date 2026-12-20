"""Route audit loggers to stdout (CloudWatch via awslogs). Student fix, see B2-F3 / A3-F1.

Only the audit loggers are raised to INFO. The root logger stays at WARNING so library INFO logs
(for example httpx request lines with internal URLs and account numbers, A4-F3) stay out of CloudWatch.
"""
import logging
import sys

AUDIT_LOGGERS = ("seir.security.audit", "gate_b2")


def configure_audit_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    for name in AUDIT_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers[:] = [handler]
        logger.setLevel(logging.INFO)
        logger.propagate = False
