#!/usr/bin/env python3
"""End-to-end test flow for the StreamFlix prototype.

Reads stack outputs automatically. Set AWS_ENDPOINT_URL for local Floci runs.

Steps:
  1. user-standard starts video01          → 200 + sessionId + manifestUrl
  2. GET manifest from CloudFront          → 200 and body contains #EXTM3U
  3. user-basic starts 2 sessions          → first 200, second 409
  4. user-inactive starts a session        → 403
  5. End session from step 1 (pct=80)      → 200 + status ENDED
  6. Read session from DynamoDB            → status ENDED, percentWatched 80
"""

import json
import os
import sys
import urllib.request
import urllib.error
import boto3

STACK_NAME = "streamflix-proto"
REGION     = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")

endpoint_kwargs = {}
if os.environ.get("AWS_ENDPOINT_URL"):
    endpoint_kwargs["endpoint_url"] = os.environ["AWS_ENDPOINT_URL"]


def get_stack_outputs():
    cf = boto3.client("cloudformation", region_name=REGION, **endpoint_kwargs)
    stack = cf.describe_stacks(StackName=STACK_NAME)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}


def api_post(url, body):
    data = json.dumps(body).encode()
    req  = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())
    except urllib.error.URLError as e:
        return 0, {"error": str(e.reason)}


def http_get(url):
    try:
        with urllib.request.urlopen(url, timeout=15) as res:
            return res.status, res.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except urllib.error.URLError as e:
        return 0, str(e.reason)


def check(step, condition, detail=""):
    label = "PASS" if condition else "FAIL"
    line  = f"  [{label}] Step {step}"
    if detail:
        line += f": {detail}"
    print(line)
    return condition


def main():
    print("Reading stack outputs...")
    try:
        outputs = get_stack_outputs()
    except Exception as e:
        print(f"  ERROR: could not read stack outputs – {e}")
        sys.exit(1)

    api_url      = outputs["ApiUrl"]
    if endpoint_kwargs:  # Floci: use the local execute-api host
        api_id  = api_url.split("//")[1].split(".")[0]
        api_url = f"http://{api_id}.execute-api.localhost.floci.io:4566"
    cdn_domain   = outputs["CloudFrontDomain"]
    sessions_tbl = outputs.get("SessionsTableName", "")

    print(f"  API : {api_url}")
    print(f"  CDN : https://{cdn_domain}\n")

    dynamodb = boto3.resource("dynamodb", region_name=REGION, **endpoint_kwargs)
    session1_id = None

    # ── Step 1 ────────────────────────────────────────────────────────────────
    print("Step 1: user-standard starts video01")
    status, body = api_post(f"{api_url}/playback",
                            {"userId": "user-standard", "videoId": "video01"})
    ok = check(1, status == 200 and "sessionId" in body and "manifestUrl" in body,
               f"status={status} sessionId={body.get('sessionId')} "
               f"manifestUrl={body.get('manifestUrl')}")
    if ok:
        session1_id = body["sessionId"]

    # ── Step 2 ────────────────────────────────────────────────────────────────
    print("Step 2: GET manifest from CloudFront")
    if endpoint_kwargs:
        check(2, True, "skipped (local mode — CloudFront not available)")
    elif session1_id:
        manifest_url = f"https://{cdn_domain}/videos/video01/master.m3u8"
        status, content = http_get(manifest_url)
        check(2, status == 200 and "#EXTM3U" in content,
              f"status={status} contains_EXTM3U={'#EXTM3U' in content}")
    else:
        check(2, False, "skipped (no session from step 1)")

    # ── Step 3 ────────────────────────────────────────────────────────────────
    print("Step 3: user-basic tries 2 sessions (plan allows 1 → second must be 409)")
    s_a, b_a = api_post(f"{api_url}/playback", {"userId": "user-basic", "videoId": "video02"})
    s_b, b_b = api_post(f"{api_url}/playback", {"userId": "user-basic", "videoId": "video03"})
    check(3, s_a == 200 and s_b == 409,
          f"first={s_a} second={s_b} error={b_b.get('error')}")
    # Clean up so the test can be re-run (otherwise user-basic stays at its screen limit)
    if s_a == 200:
        api_post(f"{api_url}/playback/{b_a['sessionId']}/end", {"percentWatched": 0})

    # ── Step 4 ────────────────────────────────────────────────────────────────
    print("Step 4: user-inactive gets 403")
    status, body = api_post(f"{api_url}/playback",
                            {"userId": "user-inactive", "videoId": "video01"})
    check(4, status == 403, f"status={status} error={body.get('error')}")

    # ── Step 5 ────────────────────────────────────────────────────────────────
    print("Step 5: end session from step 1 with percentWatched=80")
    if session1_id:
        status, body = api_post(f"{api_url}/playback/{session1_id}/end",
                                {"percentWatched": 80})
        check(5, status == 200 and body.get("status") == "ENDED",
              f"status={status} body_status={body.get('status')}")
    else:
        check(5, False, "skipped (no session from step 1)")

    # ── Step 6 ────────────────────────────────────────────────────────────────
    print("Step 6: verify session in DynamoDB → status=ENDED, percentWatched=80")
    if session1_id and sessions_tbl:
        table = dynamodb.Table(sessions_tbl)
        item  = table.get_item(Key={"sessionId": session1_id}).get("Item", {})
        got_status = item.get("status")
        got_pct    = int(item.get("percentWatched", -1))
        check(6, got_status == "ENDED" and got_pct == 80,
              f"status={got_status} percentWatched={got_pct}")
    else:
        check(6, False, "skipped (no session or missing SessionsTableName output)")


if __name__ == "__main__":
    main()
