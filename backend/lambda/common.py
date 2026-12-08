"""Shared helpers: HTTP responses, input parsing, Bedrock Converse call."""
import json
import logging
import os

import boto3
from botocore.config import Config
from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MODEL_ID = os.environ["MODEL_ID"]
ALLOWED_ORIGIN = os.environ["ALLOWED_ORIGIN"]
MAX_BODY_BYTES = 100_000

# Lambda timeout is 25 s; keep the Bedrock call under it.
_bedrock = boto3.client(
    "bedrock-runtime",
    config=Config(read_timeout=21, connect_timeout=3, retries={"max_attempts": 1}),
)


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def respond(status, payload):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
            "Access-Control-Allow-Headers": "Content-Type,x-api-key",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
            "Vary": "Origin",
            "Cache-Control": "no-store",
        },
        "body": json.dumps(payload),
    }


def parse_body(event):
    raw = event.get("body")
    if not raw or event.get("isBase64Encoded"):
        raise ApiError(400, "Request body must be JSON.")
    if len(raw.encode("utf-8")) > MAX_BODY_BYTES:
        raise ApiError(413, "Request is too large.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise ApiError(400, "Request body is not valid JSON.")
    if not isinstance(data, dict):
        raise ApiError(400, "Request body must be a JSON object.")
    return data


def clean_inputs(raw, allowed_fields, max_len=4000):
    """Keep only whitelisted string fields, truncated to max_len."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ApiError(400, "'inputs' must be an object.")
    out = {}
    for key in allowed_fields:
        value = raw.get(key)
        if value is None:
            continue
        if not isinstance(value, (str, int, float)):
            raise ApiError(400, f"Field '{key}' must be text.")
        text = str(value).strip()
        if text:
            out[key] = text[:max_len]
    return out


def converse(system_text, messages, max_tokens):
    """Call Bedrock Converse. Only maxTokens is sent in inferenceConfig."""
    try:
        resp = _bedrock.converse(
            modelId=MODEL_ID,
            system=[{"text": system_text}],
            messages=messages,
            inferenceConfig={"maxTokens": max_tokens},
        )
    except (ReadTimeoutError, ConnectTimeoutError, EndpointConnectionError):
        logger.exception("Bedrock network timeout")
        raise ApiError(504, "The AI model took too long to respond. Please try again.")
    except ClientError as err:
        code = err.response.get("Error", {}).get("Code", "")
        logger.error("Bedrock ClientError %s: %s", code, err)
        if code == "ThrottlingException":
            raise ApiError(429, "The AI service is busy. Please wait a moment and try again.")
        if code == "ModelTimeoutException":
            raise ApiError(504, "The AI model took too long to respond. Please try again.")
        raise ApiError(502, "The AI service returned an error. Please try again later.")

    blocks = resp.get("output", {}).get("message", {}).get("content", [])
    text = "".join(b.get("text", "") for b in blocks).strip()
    if not text:
        raise ApiError(502, "The AI model returned an empty response.")
    if resp.get("stopReason") == "max_tokens":
        text += "\n\n*(Response was cut off because it reached the length limit.)*"
    return text


def handle(fn, event, context):
    """Run fn(event) and convert errors into JSON responses."""
    if (event.get("httpMethod") or "").upper() == "OPTIONS":
        return respond(200, {})
    try:
        return respond(200, fn(event))
    except ApiError as err:
        return respond(err.status, {"error": err.message})
    except Exception:  # noqa: BLE001
        logger.exception("Unhandled error")
        return respond(500, {"error": "Unexpected server error."})
